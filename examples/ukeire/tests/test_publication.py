import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from decimal import Decimal

import psycopg
import pytest
from psycopg.types.json import Jsonb

from contract_delivery import delivery, validation
from contract_delivery.__main__ import main
from contract_delivery.delivery import (
    prepare_candidate,
    publish_candidate,
    validate_candidate,
)
from contract_delivery.models import DeliveryRequest, delivery_id
from contract_delivery.store import connect_target, execute, source_digest, stage
from contract_delivery.tpch_snapshots import REVISION_SNAPSHOTS, snapshot_for_revision
from contract_delivery.validation import CONTRACT_PATH

pytestmark = pytest.mark.integration


def request(revision=0, month="1995-09"):
    return DeliveryRequest(
        reporting_month=month,
        candidate_revision=revision,
    )


def state(connection, month="1995-09"):
    return execute(
        connection,
        "tests/sql/publication_state.sql",
        {"reporting_month": date.fromisoformat(f"{month}-01")},
    ).fetchone()


def run_delivery(candidate, contract_path=CONTRACT_PATH):
    prepare_candidate(
        candidate,
        snapshot_for_revision(candidate.candidate_revision),
        contract_path=contract_path,
    )
    checked = validate_candidate(candidate, contract_path)
    if checked["status"] not in ("validated", "published"):
        return checked
    return publish_candidate(candidate, contract_path)


def test_line_item_total_amount_follows_tpch(source_admin_database, database):
    arguments = (Decimal("10.01"), Decimal("0.01"), Decimal("0.01"))
    for connection in (source_admin_database, database):
        result = connection.execute(
            "SELECT tpch.line_item_total_amount(%s, %s, %s)", arguments
        ).fetchone()
        assert result[0] == Decimal("9.99")


def test_tpch_snapshot_month_scope(source_database, runtime_database):
    contract_digest, _ = validation.load_active_contract()
    schema = os.environ["TARGET_DB_SCHEMA"]
    options = f"{os.environ.get('PGOPTIONS', '')} -c search_path={schema}"
    with connect_target(options=options) as probe:
        assert execute(probe, "deploy/sql/check_target_schema.sql").fetchone() == (schema, True)
    for revision in (0, 1, 2):
        candidate = request(revision)
        snapshot = snapshot_for_revision(revision)
        sources = (snapshot.orders_schema, snapshot.items_schema)
        source_keys = execute(
            source_database,
            "tests/sql/source_month_keys.sql",
            {"month_start": candidate.month_start, "next_month_start": candidate.next_month_start},
            orders_schema=sources[0],
            lines_schema=sources[1],
        ).fetchall()
        keys = [(row["key_kind"], row["order_key"], row["line_number"]) for row in source_keys]
        order_keys = [key for kind, key, _ in keys if kind == 0]
        assert 0 < len(order_keys) < 2204
        assert len(keys) - len(order_keys) > len(order_keys)
        assert 1575 in order_keys
        prepared = prepare_candidate(candidate, snapshot_for_revision(revision))
        assert prepared["status"] == "pending"
        assert prepared["reporting_month"] == candidate.month_start
        assert prepared["candidate_revision"] == revision
        assert prepared["snapshot_name"] == snapshot_for_revision(revision).name
        assert prepared["source_snapshot_at"] == snapshot_for_revision(revision).source_snapshot_at
        assert prepared["delivery_id"] == delivery_id(candidate.reporting_month, revision)
        assert prepared["input_digest"].startswith("sha256-rows-v1:")
        assert prepared["contract_digest"] == contract_digest
        staged_keys = execute(
            runtime_database,
            "tests/sql/staged_keys.sql",
            {"delivery_id": prepared["delivery_id"]},
        ).fetchall()
        assert staged_keys == keys


def test_preparation_uses_supplied_snapshot(source_database, runtime_database):
    candidate = request()
    selected = snapshot_for_revision(2)
    prepared = prepare_candidate(candidate, selected)
    period = (candidate.month_start, candidate.next_month_start)

    assert prepared["snapshot_name"] == selected.name
    assert prepared["source_snapshot_at"] == selected.source_snapshot_at
    original = snapshot_for_revision(0)
    with source_database.transaction():
        selected_digest = source_digest(
            source_database,
            (selected.orders_schema, selected.items_schema),
            *period,
        )
        original_digest = source_digest(
            source_database,
            (original.orders_schema, original.items_schema),
            *period,
        )
    assert prepared["input_digest"] == selected_digest
    assert prepared["input_digest"] != original_digest


def test_corrected_publishes_before_delayed_original(runtime_database):
    corrected = run_delivery(request(2))
    assert corrected["status"] == "published"
    assert state(runtime_database)[0] == delivery_id("1995-09", 2)
    original = run_delivery(request())
    assert original["status"] == "stale"
    assert publish_candidate(request()) == original
    assert validate_candidate(request()) == original
    assert state(runtime_database)[0] == corrected["delivery_id"]


def test_airflow_commands_gate_publication(runtime_database, monkeypatch, capsys):
    def invoke(command, candidate):
        monkeypatch.setattr(
            sys,
            "argv",
            ["contract_delivery", command, candidate.model_dump_json()],
        )
        exit_code = main()
        return exit_code, json.loads(capsys.readouterr().out)

    assert invoke("prepare", request())[1]["status"] == "pending"
    assert invoke("publish", request())[0] == 1
    assert invoke("validate", request())[0] == 0
    assert state(runtime_database)[0] is None
    assert invoke("publish", request())[0] == 0
    assert invoke("prepare", request(1))[0] == 0
    code, result = invoke("validate", request(1))
    assert code == 1
    assert result["status"] == "held"
    assert result["reporting_month"] == "1995-09"
    assert result["candidate_revision"] == 1
    assert result["snapshot_name"] == "Order total updated, item charges unchanged"
    assert result["source_snapshot_at"] == snapshot_for_revision(1).source_snapshot_at.isoformat()
    assert result["evidence"]["failed_rules"] == [
        {"rule": "order-charge-match", "measured_count": 1}
    ]
    assert result["validator_run_id"]
    assert invoke("publish", request(1))[0] == 1
    assert state(runtime_database)[0] == delivery_id("1995-09", 0)


@pytest.mark.separate_instances
def test_publication_and_replay(runtime_database, monkeypatch):
    monkeypatch.setitem(
        REVISION_SNAPSHOTS,
        1,
        snapshot_for_revision(1)._replace(
            source_snapshot_at=snapshot_for_revision(2).source_snapshot_at + timedelta(days=1)
        ),
    )
    baseline = run_delivery(request())
    october = run_delivery(request(month="1995-10"))
    assert october["status"] == "published"
    october_parameters = {"reporting_month": date(1995, 10, 1)}
    october_data = execute(
        runtime_database, "tests/sql/accepted_month.sql", october_parameters
    ).fetchone()
    assert all(october_data)
    held = run_delivery(request(1))
    assert (baseline["status"], held["status"]) == ("published", "held")
    evidence = held["evidence"]
    assert evidence["checked_orders"] > 0
    assert evidence["failed_orders"] == 1
    assert evidence["failure_rate"] == 1 / evidence["checked_orders"]
    assert evidence["diagnostics_available"] is True
    assert len(evidence["examples"]) == 1
    assert evidence["examples"][0]["order_key"] == 1575
    assert evidence["examples"][0]["discrepancy"] == "-537.65"
    assert held["report"]["result"] == "failed"
    baseline_count = state(runtime_database)[2]
    assert baseline_count == evidence["checked_orders"]

    candidate = request(2)
    prepare_candidate(candidate, snapshot_for_revision(candidate.candidate_revision))
    validated = validate_candidate(candidate)
    assert validated["status"] == "validated"

    def unexpected_source(*args, **kwargs):
        raise AssertionError("Retained validation and publication must not read source")

    with monkeypatch.context() as patched:
        patched.setattr(delivery, "connect_source", unexpected_source)
        assert validate_candidate(candidate) == validated
        corrected = publish_candidate(candidate)
        assert publish_candidate(candidate) == corrected
    assert corrected["status"] == "published"
    assert (
        baseline["source_snapshot_at"]
        < corrected["source_snapshot_at"]
        < held["source_snapshot_at"]
    )
    assert state(runtime_database) == (delivery_id("1995-09", 2), 4, baseline_count)

    def unexpected_validation(*args):
        raise AssertionError("Replay must reuse retained report")

    monkeypatch.setattr(delivery, "validate", unexpected_validation)
    assert run_delivery(request(1)) == held
    assert run_delivery(request(2)) == corrected
    assert run_delivery(request()) == baseline
    assert state(runtime_database)[0] == delivery_id("1995-09", 2)
    assert state(runtime_database, "1995-10")[0] == october["delivery_id"]
    assert (
        execute(runtime_database, "tests/sql/accepted_month.sql", october_parameters).fetchone()
        == october_data
    )


def test_newer_timestamp_replaces_higher_revision(runtime_database, monkeypatch):
    monkeypatch.setitem(
        REVISION_SNAPSHOTS,
        1,
        snapshot_for_revision(1)._replace(
            source_snapshot_at=snapshot_for_revision(2).source_snapshot_at + timedelta(days=1)
        ),
    )
    newer = request(1, month="1995-10")
    older = request(2, month="1995-10")
    for candidate in (newer, older):
        prepare_candidate(candidate, snapshot_for_revision(candidate.candidate_revision))
        assert validate_candidate(candidate)["status"] == "validated"
    previous = publish_candidate(older)
    assert previous["status"] == "published"
    assert publish_candidate(newer)["status"] == "published"
    assert publish_candidate(older) == previous
    assert validate_candidate(older) == previous
    assert state(runtime_database, "1995-10")[0] == delivery_id("1995-10", 1)


@pytest.mark.parametrize("failure", ["incomplete", "native-error", "exception"])
def test_validator_failure_preserves_pending(runtime_database, monkeypatch, failure):
    original = delivery.validate
    candidate = request()
    prepared = prepare_candidate(candidate, snapshot_for_revision(candidate.candidate_revision))

    def incomplete_report(*args):
        report = original(*args)
        report.checks.pop()
        return report

    def unavailable(*args, **kwargs):
        raise RuntimeError("validator unavailable")

    with monkeypatch.context() as patched:
        if failure == "incomplete":
            patched.setattr(delivery, "validate", incomplete_report)
        elif failure == "native-error":
            patched.setattr("datacontract.data_contract.execute_data_contract_test", unavailable)
        else:
            patched.setattr(delivery, "validate", unavailable)
        if failure == "exception":
            with pytest.raises(RuntimeError, match="validator unavailable"):
                validate_candidate(candidate)
            assert publish_candidate(candidate) == prepared
        else:
            pending = validate_candidate(candidate)
            assert pending["status"] == "pending"
            assert pending["report"]["runId"]
            if failure == "native-error":
                assert pending["report"]["result"] == "error"
                assert any(check["result"] == "error" for check in pending["report"]["checks"])
            assert publish_candidate(candidate) == pending
    assert state(runtime_database)[0] is None
    assert validate_candidate(candidate)["status"] == "validated"
    assert publish_candidate(candidate)["status"] == "published"


def test_changed_input_and_contract_conflict(runtime_database, source_admin_database, tmp_path):
    original = run_delivery(request())
    execute(source_admin_database, "tests/sql/mutate_source.sql", {"delta": 1})
    try:
        with pytest.raises(ValueError, match="stored fields: input_digest"):
            run_delivery(request())
    finally:
        execute(source_admin_database, "tests/sql/mutate_source.sql", {"delta": -1})
    contract = tmp_path / "orders.yaml"
    contract.write_text(CONTRACT_PATH.read_text().replace("mustBe: 0", "mustBe: 1", 1))
    with pytest.raises(ValueError, match="stored fields: contract_digest"):
        run_delivery(request(), contract)
    with pytest.raises(ValueError, match="conflicts with contract"):
        validate_candidate(request(), contract)
    with pytest.raises(ValueError, match="conflicts with contract"):
        publish_candidate(request(), contract)
    changed_snapshot = snapshot_for_revision(0)._replace(
        source_snapshot_at=snapshot_for_revision(0).source_snapshot_at + timedelta(seconds=1)
    )
    with pytest.raises(ValueError, match="stored fields: source_snapshot_at"):
        prepare_candidate(request(), changed_snapshot)
    assert run_delivery(request()) == original


def test_source_timestamp_collision_rejects_other_identity(runtime_database):
    original = prepare_candidate(request(), snapshot_for_revision(0))
    colliding_snapshot = snapshot_for_revision(2)._replace(
        source_snapshot_at=original["source_snapshot_at"]
    )
    with pytest.raises(psycopg.errors.UniqueViolation):
        prepare_candidate(request(2), colliding_snapshot)
    assert state(runtime_database) == (None, 1, 0)


def test_contract_wording_changes_preserve_publication_and_replay(runtime_database, tmp_path):
    candidate = request()
    prepared = prepare_candidate(candidate, snapshot_for_revision(candidate.candidate_revision))
    fingerprint, contract = delivery.load_active_contract()
    contract.name = "Updated display name"
    contract.description.purpose = "Updated publication description"
    contract.schema_[0].description = "Updated order description"
    for rule in contract.schema_[0].quality:
        rule.name = f"Updated label for {rule.id}"
        rule.description = f"Updated explanation for {rule.id}"
    contract_path = tmp_path / "orders.yaml"
    contract_path.write_text(
        "# Editorial change\n"
        + contract.model_dump_json(by_alias=True, exclude_none=True, indent=2)
        + "\n"
    )
    assert delivery.load_active_contract(contract_path)[0] == fingerprint
    assert (
        prepare_candidate(
            candidate,
            snapshot_for_revision(candidate.candidate_revision),
            contract_path=contract_path,
        )
        == prepared
    )
    assert validate_candidate(candidate, contract_path)["status"] == "validated"
    published = publish_candidate(candidate)
    assert published["status"] == "published"
    assert run_delivery(candidate, contract_path) == published


@pytest.mark.parametrize("faults", [2, 12])
def test_diagnostic_matches_contract_and_is_bounded(
    runtime_database, source_admin_database, faults
):
    candidate = request(1)
    parameters = {
        "month_start": candidate.month_start,
        "next_month_start": candidate.next_month_start,
        "order_limit": faults,
        "delta": 1,
    }
    faulty_keys = {
        row[0]
        for row in execute(
            source_admin_database, "tests/sql/mutate_month_orders.sql", parameters
        ).fetchall()
    } | {1575}
    try:
        held = run_delivery(candidate)
        assert held["status"] == "held"
        assert held["evidence"]["failed_orders"] == faults + 1
        examples = held["evidence"]["examples"]
        assert [row["order_key"] for row in examples] == sorted(faulty_keys)[:10]
        for row in examples:
            discrepancy = Decimal("-537.65") if row["order_key"] == 1575 else Decimal("1.00")
            assert Decimal(row["discrepancy"]) == discrepancy
            assert Decimal(row["declared_total"]) - Decimal(row["calculated_total"]) == discrepancy
            assert row["missing_lines"] is False
    finally:
        execute(
            source_admin_database,
            "tests/sql/mutate_month_orders.sql",
            parameters | {"delta": -1},
        )


def test_source_change_outside_month_does_not_change_identity(
    runtime_database, source_admin_database
):
    baseline = run_delivery(request())
    change = {"month_start": date(1995, 10, 1), "next_month_start": date(1995, 11, 1), "delta": 1}
    execute(source_admin_database, "tests/sql/mutate_raw_month_order.sql", change)
    try:
        assert run_delivery(request()) == baseline
    finally:
        execute(
            source_admin_database,
            "tests/sql/mutate_raw_month_order.sql",
            change | {"delta": -1},
        )


@pytest.mark.parametrize("failure", ["query", "value"])
def test_diagnostic_error_preserves_held_result(runtime_database, monkeypatch, failure):
    original = validation.execute
    original_validate = delivery.validate

    def unavailable(connection, filename, *args, **kwargs):
        if filename == "sql/violations.sql":
            raise psycopg.OperationalError("diagnostic unavailable")
        return original(connection, filename, *args, **kwargs)

    def invalid_diagnostic(*args):
        report = original_validate(*args)
        check = next(check for check in report.checks if check.qualityId == "nonempty")
        check.diagnostics["value"] = "unavailable"
        return report

    assert run_delivery(request())["status"] == "published"
    if failure == "query":
        monkeypatch.setattr(validation, "execute", unavailable)
    else:
        monkeypatch.setattr(delivery, "validate", invalid_diagnostic)
    held = run_delivery(request(1))
    assert held["status"] == "held"
    assert held["report"]["result"] == "failed"
    assert held["report"]["runId"]
    assert held["evidence"]["diagnostics_available"] is False
    assert held["evidence"]["examples"] == []
    assert held["evidence"]["checked_orders"] is None
    assert held["evidence"]["failed_orders"] is None
    assert held["evidence"]["failure_rate"] is None
    assert publish_candidate(request(1)) == held
    assert state(runtime_database)[0] == delivery_id("1995-09", 0)


def test_publication_transaction_rolls_back(runtime_database, monkeypatch):
    original = delivery.execute

    def interrupted(connection, filename, *args, **kwargs):
        if filename == "sql/update_status.sql":
            raise RuntimeError("Interrupted before publication commit")
        return original(connection, filename, *args, **kwargs)

    monkeypatch.setattr(delivery, "execute", interrupted)
    with pytest.raises(RuntimeError):
        run_delivery(request())
    assert state(runtime_database)[0] is None
    monkeypatch.setattr(delivery, "execute", original)
    assert publish_candidate(request())["status"] == "published"


def test_concurrent_replay_publishes_once(runtime_database):
    with ThreadPoolExecutor(max_workers=2) as workers:
        results = list(workers.map(lambda _: run_delivery(request()), range(2)))
    assert results[0] == results[1]
    assert state(runtime_database)[0] == delivery_id("1995-09", 0)


def test_concurrent_versions_keep_newest_publication(runtime_database):
    with ThreadPoolExecutor(max_workers=2) as workers:
        results = list(workers.map(run_delivery, (request(2), request())))
    assert {result["status"] for result in results} <= {"published", "stale"}
    assert state(runtime_database)[0] == delivery_id("1995-09", 2)


def test_validator_cannot_publish(runtime_database, monkeypatch):
    prepared = prepare_candidate(request(), snapshot_for_revision(0))
    with monkeypatch.context() as environment:
        environment.setenv("TARGET_DB_USER", os.environ["TARGET_VALIDATOR_USER"])
        environment.setenv("TARGET_DB_PASSWORD", os.environ["TARGET_VALIDATOR_PASSWORD"])
        with connect_target(autocommit=True) as validator:
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                execute(
                    validator,
                    "tests/sql/missing_lines.sql",
                    {"delivery_id": prepared["delivery_id"]},
                )
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                execute(
                    validator,
                    "sql/publish.sql",
                    {"delivery_id": prepared["delivery_id"]},
                )
            assert (
                execute(
                    validator,
                    "sql/record_decision.sql",
                    {
                        "delivery_id": prepared["delivery_id"],
                        "status": "published",
                        "report": Jsonb({}),
                        "evidence": None,
                    },
                ).fetchone()
                is None
            )
        validated = validate_candidate(request())
        assert validated["status"] == "validated"
        assert validated["report"]["result"] == "passed"
        assert validated["report"]["runId"]
    assert validate_candidate(request()) == validated
    assert publish_candidate(request())["status"] == "published"


@pytest.mark.separate_instances
def test_runtime_roles(database, source_database):
    source_role = execute(source_database, "tests/sql/role_capabilities.sql").fetchone()
    assert (source_role["rolsuper"], source_role["can_create"]) == (False, False)
    assert execute(database, "tests/sql/role_capabilities.sql").fetchone() == (False, True)


def test_empty_and_missing_lines(runtime_database, monkeypatch):
    empty_request = request(month="1900-01")
    empty = run_delivery(empty_request)
    assert empty["status"] == "held"
    assert empty["evidence"]["checked_orders"] == 0
    assert empty["evidence"]["failure_rate"] is None
    assert empty["evidence"]["examples"] == []
    assert empty["evidence"]["failed_rules"] == [{"rule": "nonempty", "measured_count": 0}]
    assert publish_candidate(empty_request) == empty
    assert state(runtime_database, empty_request.reporting_month)[0] is None

    def missing_lines(source, target, identity, *args):
        stage(source, target, identity, *args)
        execute(target, "tests/sql/missing_lines.sql", {"delivery_id": identity})

    monkeypatch.setattr(delivery, "stage", missing_lines)
    missing = run_delivery(request())
    assert missing["status"] == "held"
    assert missing["evidence"]["failed_orders"] == 1
    assert len(missing["evidence"]["examples"]) == 1
    example = missing["evidence"]["examples"][0]
    assert example["order_key"] == 1575
    assert example["missing_lines"] is True
    assert example["calculated_total"] is None
    assert example["discrepancy"] is None
    assert publish_candidate(request()) == missing
    assert state(runtime_database)[0] is None


def test_database_rejects_duplicate_line(database, source_database):
    candidate = request()
    identity = delivery_id(candidate.reporting_month, candidate.candidate_revision)
    snapshot = snapshot_for_revision(0)
    with source_database.transaction(), database.transaction():
        stage(
            source_database,
            database,
            identity,
            (snapshot.orders_schema, snapshot.items_schema),
            candidate.month_start,
            candidate.next_month_start,
        )
    with pytest.raises(psycopg.errors.UniqueViolation), database.transaction():
        execute(database, "tests/sql/duplicate_line.sql", {"delivery_id": identity})
