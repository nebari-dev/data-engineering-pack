import sys
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from openlineage.client.event_v2 import RunState

from contract_delivery import lineage
from contract_delivery.__main__ import main
from contract_delivery.models import DeliveryRequest, Snapshot


class RecordingClient:
    def __init__(self):
        self.events = []

    def emit(self, event):
        self.events.append(event)


def setup_lineage(monkeypatch):
    client = RecordingClient()
    monkeypatch.setattr(lineage, "OpenLineageClient", lambda **_: client)
    monkeypatch.setenv(
        "OPENLINEAGE_PARENT_ID", f"default/ukeire_orders.prepare_candidate/{uuid4()}"
    )
    monkeypatch.setenv("OPENLINEAGE_URL", "http://marquez:80")
    for role, database in (("SOURCE", "tpch_source"), ("TARGET", "orders_target")):
        monkeypatch.setenv(f"{role}_DB_HOST", "store")
        monkeypatch.setenv(f"{role}_DB_PORT", "5432")
        monkeypatch.setenv(f"{role}_DB_NAME", database)
    monkeypatch.setenv("TARGET_DB_SCHEMA", "order_contract")
    return client


def request(revision):
    return DeliveryRequest(
        reporting_month="1995-09",
        candidate_revision=revision,
    )


def test_prepare_emits_selected_source_and_committed_candidate(monkeypatch):
    client = setup_lineage(monkeypatch)
    run = lineage.LineageRun("prepare", request(1))
    snapshot = Snapshot(
        "Selected source",
        "alternate_orders",
        "alternate_items",
        datetime(2026, 9, 15, tzinfo=UTC),
    )
    run.start()
    run.finish(RunState.COMPLETE, {"status": "pending"}, snapshot=snapshot)

    start, completed = client.events
    assert (start.eventType, completed.eventType) == (RunState.START, RunState.COMPLETE)
    assert start.run.runId == completed.run.runId
    assert completed.run.facets["parent"].job.name == "ukeire_orders.prepare_candidate"
    assert {dataset.name for dataset in completed.inputs} == {
        "tpch_source.alternate_orders.orders",
        "tpch_source.alternate_items.lineitem",
    }
    assert {dataset.name for dataset in completed.outputs} == {
        "orders_target.order_contract.staged_order",
        "orders_target.order_contract.staged_lineitem",
    }


def test_held_and_stale_publication_never_emit_accepted_output(monkeypatch):
    client = setup_lineage(monkeypatch)
    candidate = request(1)
    lineage.LineageRun("validate", candidate).finish(RunState.FAIL, {"status": "held"})
    assert client.events[-1].outputs == []
    assert {dataset.name for dataset in client.events[-1].inputs} == {
        "orders_target.order_contract.staged_order",
        "orders_target.order_contract.staged_lineitem",
    }

    monkeypatch.setattr(lineage, "_current_publication", lambda *_: False)
    run = lineage.LineageRun("publish", candidate)
    run.finish(RunState.COMPLETE, {"status": "published"})
    assert client.events[-1].outputs == []

    snapshot_at = datetime(2026, 9, 15, tzinfo=UTC)
    run.finish(RunState.COMPLETE, {"status": "stale", "source_snapshot_at": snapshot_at})
    assert client.events[-1].outputs == []
    parameters = client.events[-1].run.facets["executionParameters"].parameters
    assert any(
        item.key == "source_snapshot_at" and item.value == snapshot_at.isoformat()
        for item in parameters
    )

    monkeypatch.setattr(lineage, "_current_publication", lambda *_: True)
    run.finish(RunState.COMPLETE, {"status": "published"})
    assert {dataset.name for dataset in client.events[-1].outputs} == {
        "orders_target.order_contract.accepted_order",
        "orders_target.order_contract.accepted_lineitem",
    }


def test_failed_prepare_emits_terminal_event_without_datasets(monkeypatch):
    client = setup_lineage(monkeypatch)
    monkeypatch.setattr(
        sys,
        "argv",
        ["contract_delivery", "prepare", request(3).model_dump_json()],
    )
    with pytest.raises(ValueError, match="TPC H sample has no snapshot for candidate revision 3"):
        main()

    assert [event.eventType for event in client.events] == [RunState.START, RunState.FAIL]
    assert client.events[-1].inputs == []
    assert client.events[-1].outputs == []


def test_missing_preparation_snapshot_keeps_terminal_event(monkeypatch):
    client = setup_lineage(monkeypatch)
    run = lineage.LineageRun("prepare", request(1))
    run.start()
    run.finish(RunState.COMPLETE, {"status": "pending"})

    assert [event.eventType for event in client.events] == [RunState.START, RunState.COMPLETE]
    assert client.events[-1].inputs == []
    assert client.events[-1].outputs == []


def test_publication_lookup_failure_keeps_terminal_event(monkeypatch):
    client = setup_lineage(monkeypatch)

    def unavailable(*_):
        raise ConnectionError("Publication lookup unavailable")

    monkeypatch.setattr(lineage, "_current_publication", unavailable)
    run = lineage.LineageRun("publish", request(2))
    run.start()
    run.finish(RunState.COMPLETE, {"status": "published"})

    assert [event.eventType for event in client.events] == [RunState.START, RunState.COMPLETE]
    assert client.events[-1].inputs == []
    assert client.events[-1].outputs == []
