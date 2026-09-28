import sys
from datetime import UTC, date, datetime
from uuid import uuid4

import pytest
from openlineage.client.event_v2 import RunState

from contract_delivery import __main__ as cli
from contract_delivery import lineage
from contract_delivery.__main__ import main
from contract_delivery.models import DeliveryRequest


class RecordingClient:
    def __init__(self):
        self.events = []

    def emit(self, event):
        self.events.append(event)


def setup_lineage(monkeypatch):
    client = RecordingClient()
    monkeypatch.setattr(lineage, "OpenLineageClient", lambda **_: client)
    monkeypatch.setenv("OPENLINEAGE_PARENT_ID", f"default/ukeire_orders.prepare_delivery/{uuid4()}")
    monkeypatch.setenv("OPENLINEAGE_URL", "http://marquez:80")
    for role, database in (("SOURCE", "tpch_source"), ("TARGET", "orders_target")):
        monkeypatch.setenv(f"{role}_DB_HOST", "store")
        monkeypatch.setenv(f"{role}_DB_PORT", "5432")
        monkeypatch.setenv(f"{role}_DB_NAME", database)
    monkeypatch.setenv("SOURCE_DB_SCHEMA", "tpch_current")
    monkeypatch.setenv("TARGET_DB_SCHEMA", "order_contract")
    return client


def request():
    return DeliveryRequest(
        reporting_month="1995-09",
        airflow_instance_id=uuid4(),
        request_key='["ukeire_orders","manual__first"]',
    )


def result(**overrides):
    return {
        "delivery_id": uuid4(),
        "observation_sequence": 1,
        "registered_at": datetime(2026, 9, 15, tzinfo=UTC),
        "status": "pending",
    } | overrides


def test_prepare_outputs_only_created_delivery(monkeypatch):
    client = setup_lineage(monkeypatch)
    run = lineage.LineageRun("prepare", request())
    run.start()
    run.finish(RunState.COMPLETE, result(), {"delivery_created": True, "source_read": True})
    start, completed = client.events
    assert (start.eventType, completed.eventType) == (RunState.START, RunState.COMPLETE)
    assert start.run.runId == completed.run.runId
    assert {dataset.name for dataset in completed.inputs} == {
        "tpch_source.tpch_current.orders",
        "tpch_source.tpch_current.lineitem",
    }
    assert {dataset.name for dataset in completed.outputs} == {
        "orders_target.order_contract.staged_order",
        "orders_target.order_contract.staged_lineitem",
    }
    run.finish(RunState.COMPLETE, result(), {"delivery_created": False, "source_read": True})
    assert {dataset.name for dataset in client.events[-1].inputs} == {
        "tpch_source.tpch_current.orders",
        "tpch_source.tpch_current.lineitem",
    }
    assert client.events[-1].outputs == []
    run.finish(RunState.COMPLETE, result(), {"delivery_created": False, "source_read": False})
    assert client.events[-1].inputs == []
    assert client.events[-1].outputs == []


def test_publication_outputs_only_changed_pointer(monkeypatch):
    client = setup_lineage(monkeypatch)
    run = lineage.LineageRun("publish", request())
    run.finish(RunState.COMPLETE, result(status="published"), {"publication_changed": False})
    assert client.events[-1].outputs == []
    run.finish(RunState.COMPLETE, result(status="published"), {"publication_changed": True})
    assert {dataset.name for dataset in client.events[-1].outputs} == {
        "orders_target.order_contract.accepted_order",
        "orders_target.order_contract.accepted_lineitem",
    }


@pytest.mark.parametrize(
    ("command", "effects", "expected"),
    [
        (
            "prepare",
            {"delivery_created": True, "source_read": True},
            {"staged_order", "staged_lineitem"},
        ),
        ("publish", {"publication_changed": True}, {"accepted_order", "accepted_lineitem"}),
    ],
)
def test_main_passes_effects_to_lineage(monkeypatch, command, effects, expected):
    client = setup_lineage(monkeypatch)
    monkeypatch.setattr(sys, "argv", ["contract_delivery", command, request().model_dump_json()])
    delivered = result(
        reporting_month=date(1995, 9, 1),
        report=None,
        status="published" if command == "publish" else "pending",
        **effects,
    )
    monkeypatch.setattr(cli, f"{command}_delivery", lambda _: delivered)

    assert main() == 0
    assert [event.eventType for event in client.events] == [RunState.START, RunState.COMPLETE]
    assert {dataset.name.rsplit(".", 1)[-1] for dataset in client.events[-1].outputs} == expected


def test_terminal_event_survives_dataset_lookup_failure(monkeypatch):
    client = setup_lineage(monkeypatch)
    monkeypatch.setattr(lineage, "_dataset", lambda *_: 1 / 0)
    run = lineage.LineageRun("publish", request())
    run.start()
    run.finish(RunState.COMPLETE, result(status="published"), {"publication_changed": True})
    assert [event.eventType for event in client.events] == [RunState.START, RunState.COMPLETE]
    assert client.events[-1].outputs == []


def test_failed_prepare_still_emits_terminal_event(monkeypatch):
    client = setup_lineage(monkeypatch)
    monkeypatch.setattr(sys, "argv", ["contract_delivery", "prepare", request().model_dump_json()])

    def unavailable(*args, **kwargs):
        raise RuntimeError("Source unavailable")

    monkeypatch.setattr("contract_delivery.__main__.prepare_delivery", unavailable)
    with pytest.raises(RuntimeError, match="Source unavailable"):
        main()
    assert [event.eventType for event in client.events] == [RunState.START, RunState.FAIL]
    assert client.events[-1].outputs == []


@pytest.mark.parametrize(
    ("evidence", "expected"),
    [
        (
            {
                "failed_rules": [{"rule": "order-charge-match"}],
                "evidence_available": True,
                "failed_orders": 1,
                "checked_orders": 176,
                "evidence_rule": "order-charge-match",
                "examples": [{"order_key": 1575}],
            },
            (
                "rules=order-charge-match",
                "1 of 176 orders violate order-charge-match",
                "Example order 1575",
            ),
        ),
        (
            {"failed_rules": [{"rule": "nonempty"}], "evidence_available": False},
            ("rules=nonempty", "Inspect delivery.report"),
        ),
    ],
)
def test_held_delivery_has_distinct_exit_and_termination_message(
    monkeypatch, tmp_path, capsys, evidence, expected
):
    client = setup_lineage(monkeypatch)
    termination_message = tmp_path / "termination-log"
    termination_message.touch()
    monkeypatch.setattr(cli, "TERMINATION_MESSAGE_PATH", termination_message)
    monkeypatch.setattr(sys, "argv", ["contract_delivery", "validate", request().model_dump_json()])
    held = result(
        status="held",
        reporting_month=date(1995, 9, 1),
        report={"runId": "validator-run"},
        evidence=evidence,
    )
    monkeypatch.setattr(cli, "validate_delivery", lambda _: held)

    assert main() == 3
    output = capsys.readouterr()
    assert '"status": "held"' in output.out
    assert "Contract held for 1995-09" in output.err
    assert "contract=contracts/orders.yaml" in output.err
    assert all(fragment in output.err for fragment in expected)
    assert termination_message.read_text() == output.err
    assert [event.eventType for event in client.events] == [RunState.START, RunState.FAIL]
