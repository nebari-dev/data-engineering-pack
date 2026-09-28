import os
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from decimal import Decimal
from threading import Event
from types import SimpleNamespace
from uuid import UUID, uuid4

import psycopg
import pytest
from psycopg import sql
from psycopg.rows import dict_row

from contract_delivery import delivery, validation
from contract_delivery.delivery import prepare_delivery, publish_delivery, validate_delivery
from contract_delivery.models import DeliveryRequest
from contract_delivery.store import connect_store_admin, connect_target, execute
from contract_delivery.validation import (
    CONTRACT_PATH,
    bind_contract,
    failure_evidence,
    load_contract,
)

pytestmark = pytest.mark.integration
AIRFLOW_INSTANCE = UUID("2aa2e12b-8194-4d32-9fe5-bbf1ba6e3ef9")


def request(key="first", month="1995-09", instance=AIRFLOW_INSTANCE):
    return DeliveryRequest(
        reporting_month=month,
        airflow_instance_id=instance,
        request_key=key,
    )


def state(connection, month="1995-09"):
    return execute(
        connection,
        "tests/sql/publication_state.sql",
        {"reporting_month": date.fromisoformat(f"{month}-01")},
    ).fetchone()


def validate_as_validator(delivery_request, contract_path=CONTRACT_PATH):
    with pytest.MonkeyPatch.context() as credentials:
        credentials.setenv("TARGET_DB_USER", os.environ["TARGET_VALIDATOR_USER"])
        credentials.setenv("TARGET_DB_PASSWORD", os.environ["TARGET_VALIDATOR_PASSWORD"])
        return validate_delivery(delivery_request, contract_path)


def run_delivery(delivery_request, contract_path=CONTRACT_PATH):
    prepare_delivery(delivery_request, contract_path=contract_path)
    checked = validate_as_validator(delivery_request, contract_path)
    if checked["status"] != "validated":
        return checked
    return publish_delivery(delivery_request, contract_path)


def wait_for_advisory_waiter():
    deadline = time.monotonic() + 10
    with connect_target(autocommit=True) as probe:
        while time.monotonic() < deadline:
            waiting = probe.execute(
                "SELECT COUNT(*) FROM pg_locks WHERE locktype = 'advisory' AND NOT granted"
            ).fetchone()[0]
            if waiting:
                return
            time.sleep(0.05)
    raise AssertionError("Preparation did not wait for target schema lock")


def longer_lock_wait(monkeypatch):
    current = os.environ.get("PGOPTIONS", "")
    monkeypatch.setenv(
        "PGOPTIONS",
        f"{current} -c lock_timeout=30000 -c statement_timeout=45000",
    )


@pytest.fixture
def source_state(source_admin_database):
    yield source_admin_database
    execute(source_admin_database, "deploy/sql/reset_source.sql")


def test_contract_truncates_each_line_twice(runtime_database, source_state):
    execute(source_state, "tests/sql/rounding_source.sql", {"declared_per_line": Decimal("0.04")})
    assert run_delivery(request("rounded"))["status"] == "published"

    execute(source_state, "tests/sql/rounding_source.sql", {"declared_per_line": Decimal("0.05")})
    held = run_delivery(request("rounded-once"))
    assert held["status"] == "held"
    assert held["evidence"]["failed_orders"] == 1
    assert held["evidence"]["examples"][0]["order_key"] == 1575


def test_missing_lines_and_bounded_failure_examples(runtime_database, source_state):
    source_state.execute("DELETE FROM tpch_current.lineitem WHERE order_key = %s", (1575,))
    held = run_delivery(request("missing-lines"))
    example = held["evidence"]["examples"][0]
    assert held["status"] == "held"
    assert example["order_key"] == 1575
    assert example["missing_lines"] is True
    assert example["calculated_total"] is None
    assert example["discrepancy"] is None

    execute(source_state, "deploy/sql/reset_source.sql")
    execute(source_state, "tests/sql/failure_samples.sql")
    many = run_delivery(request("many-failures"))
    assert many["evidence"]["failed_orders"] == 12
    assert len(many["evidence"]["examples"]) == 10
    keys = [row["order_key"] for row in many["evidence"]["examples"]]
    assert keys == sorted(keys)


def test_source_observation_hold_correction_and_reversion(
    runtime_database, source_state, monkeypatch
):
    schema = os.environ["TARGET_DB_SCHEMA"]
    options = f"{os.environ.get('PGOPTIONS', '')} -c search_path={schema}"
    with connect_target(options=options) as probe:
        assert execute(probe, "deploy/sql/check_target_schema.sql").fetchone() == (
            schema,
            True,
            os.environ["TARGET_DB_OWNER_ROLE"],
        )

    first = request()
    original = run_delivery(first)
    assert original["status"] == "published"
    assert original["observation_sequence"] > 0
    assert original["registered_at"].utcoffset() is not None
    assert state(runtime_database)[0] == original["delivery_id"]

    unchanged = prepare_delivery(request("unchanged"))
    assert unchanged["delivery_id"] == original["delivery_id"]
    assert unchanged["delivery_created"] is False
    assert unchanged["source_read"] is True
    assert publish_delivery(request("unchanged"))["publication_changed"] is False

    execute(source_state, "deploy/sql/apply_total_change.sql")
    held_request = request("total-only")
    held = run_delivery(held_request)
    assert held["status"] == "held"
    assert held["observation_sequence"] > original["observation_sequence"]
    assert held["evidence"]["failed_orders"] == 1
    assert held["evidence"]["examples"][0]["order_key"] == 1575
    assert held["evidence"]["examples"][0]["declared_total"] == "237999.69"
    assert held["evidence"]["examples"][0]["calculated_total"] == "238537.34"
    assert held["evidence"]["examples"][0]["discrepancy"] == "-537.65"
    assert held["evidence"]["evidence_rule"] == "order-charge-match"
    assert held["evidence"]["evidence_query_digest"]
    assert state(runtime_database)[0] == original["delivery_id"]
    assert prepare_delivery(request("same-fault"))["delivery_id"] == held["delivery_id"]

    execute(source_state, "deploy/sql/apply_line_change.sql")
    corrected = run_delivery(request("complete"))
    assert corrected["status"] == "published"
    assert corrected["observation_sequence"] > held["observation_sequence"]
    assert state(runtime_database)[0] == corrected["delivery_id"]

    def unexpected_evidence(*_):
        raise AssertionError("Decided delivery must retain original evidence")

    with monkeypatch.context() as patched:
        patched.setattr(validation, "evidence_statement", unexpected_evidence)
        replayed_hold = validate_as_validator(held_request)
    assert replayed_hold["status"] == "held"
    assert replayed_hold["evidence"] == held["evidence"]

    assert prepare_delivery(first)["delivery_id"] == original["delivery_id"]
    assert publish_delivery(first)["publication_changed"] is False
    assert state(runtime_database)[0] == corrected["delivery_id"]

    execute(source_state, "deploy/sql/reset_source.sql")
    assert state(runtime_database)[0] == corrected["delivery_id"]
    reverted = run_delivery(request("reverted"))
    assert reverted["status"] == "published"
    assert reverted["delivery_id"] != original["delivery_id"]
    assert reverted["observation_sequence"] > corrected["observation_sequence"]
    assert state(runtime_database)[0] == reverted["delivery_id"]
    assert state(runtime_database)[1] == 4


def test_independent_source_and_target_databases(runtime_database, source_state):
    original = run_delivery(request())
    october = run_delivery(request("october", "1995-10"))
    assert (original["status"], october["status"]) == ("published", "published")
    assert state(runtime_database)[0] == original["delivery_id"]
    assert state(runtime_database, "1995-10")[0] == october["delivery_id"]


def test_new_request_resumes_pending_delivery(runtime_database):
    first = prepare_delivery(request("prepare-only"))
    resumed_request = request("resume")
    resumed = prepare_delivery(resumed_request)
    assert resumed["delivery_id"] == first["delivery_id"]
    assert resumed["delivery_created"] is False
    assert validate_as_validator(resumed_request)["status"] == "validated"
    assert publish_delivery(resumed_request)["publication_changed"] is True
    assert state(runtime_database)[0] == first["delivery_id"]


def test_retry_after_source_changes_uses_exact_binding(runtime_database, source_state, monkeypatch):
    first = request()
    prepared = prepare_delivery(first)
    execute(source_state, "deploy/sql/apply_total_change.sql")

    def unexpected_source(**_):
        raise AssertionError("Bound request must not reconnect to source")

    with monkeypatch.context() as patched:
        patched.setattr(delivery, "connect_source", unexpected_source)
        replay = prepare_delivery(first)
    assert replay["delivery_id"] == prepared["delivery_id"]
    assert replay["delivery_created"] is False
    assert replay["source_read"] is False
    next_observation = prepare_delivery(request("later"))
    assert next_observation["delivery_id"] != prepared["delivery_id"]
    assert next_observation["delivery_created"] is True
    assert next_observation["source_read"] is True


def test_new_airflow_identity_does_not_reuse_request_binding(runtime_database, source_state):
    first = prepare_delivery(request())
    execute(source_state, "deploy/sql/apply_total_change.sql")
    second = prepare_delivery(request(instance=uuid4()))
    assert second["delivery_id"] != first["delivery_id"]


def test_changed_executable_contract_rejects_old_request(runtime_database, tmp_path):
    first = request()
    original = prepare_delivery(first)
    contract = tmp_path / "orders.yaml"
    contract.write_text(CONTRACT_PATH.read_text().replace("mustBe: 0", "mustBe: 1", 1))
    with pytest.raises(ValueError, match="different executable contract"):
        prepare_delivery(first, contract_path=contract)
    with pytest.raises(ValueError, match="different executable contract"):
        validate_as_validator(first, contract)
    changed = prepare_delivery(request("changed-policy"), contract_path=contract)
    assert changed["delivery_id"] != original["delivery_id"]
    assert changed["input_digest"] == original["input_digest"]


def test_contract_wording_changes_preserve_binding(runtime_database, tmp_path):
    first = request()
    original = prepare_delivery(first)
    contract = tmp_path / "orders.yaml"
    contract.write_text(
        CONTRACT_PATH.read_text().replace(
            "name: Order total reconciliation", "name: Monthly order check", 1
        )
    )
    replay = prepare_delivery(first, contract_path=contract)
    assert replay["delivery_id"] == original["delivery_id"]
    assert replay["delivery_created"] is False


def test_failed_binding_rolls_back_staged_rows(runtime_database, monkeypatch):
    original = delivery.execute

    def interrupted(connection, filename, *args, **kwargs):
        if filename == "sql/bind_request.sql":
            raise RuntimeError("Interrupted before binding commit")
        return original(connection, filename, *args, **kwargs)

    with monkeypatch.context() as patched:
        patched.setattr(delivery, "execute", interrupted)
        with pytest.raises(RuntimeError, match="binding commit"):
            prepare_delivery(request())
    assert state(runtime_database) == (None, 0, 0)
    assert prepare_delivery(request())["delivery_created"] is True


def test_publisher_cannot_change_staging_or_approve_itself(runtime_database):
    first = request()
    prepared = prepare_delivery(first)
    schema = os.environ["TARGET_DB_SCHEMA"]
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        runtime_database.execute(f'TRUNCATE "{schema}".staged_order CASCADE')
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        runtime_database.execute(f'UPDATE "{schema}".delivery SET status = %s', ("validated",))
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        runtime_database.execute(
            f'INSERT INTO "{schema}".publication '
            "(reporting_month, delivery_id, observation_sequence) VALUES (%s, %s, %s)",
            (
                prepared["reporting_month"],
                prepared["delivery_id"],
                prepared["observation_sequence"],
            ),
        )
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        runtime_database.execute(
            f'ALTER TABLE "{schema}".staged_order DISABLE TRIGGER sealed_order'
        )
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        execute(
            runtime_database,
            "sql/record_decision.sql",
            {
                "delivery_id": prepared["delivery_id"],
                "status": "validated",
                "report": None,
                "evidence": None,
            },
        )
    with pytest.raises(psycopg.errors.RaiseException, match="validated status"):
        execute(runtime_database, "sql/publish.sql", {"delivery_id": prepared["delivery_id"]})
    with pytest.raises(psycopg.errors.RaiseException, match="Request month does not match"):
        execute(
            runtime_database,
            "sql/bind_request.sql",
            {
                "airflow_instance_id": AIRFLOW_INSTANCE,
                "request_key": "wrong-month",
                "reporting_month": date(1995, 10, 1),
                "delivery_id": prepared["delivery_id"],
            },
        )
    assert state(runtime_database)[0] is None
    assert validate_as_validator(first)["status"] == "validated"
    assert publish_delivery(first)["publication_changed"] is True


def test_registration_rejects_staged_order_outside_month(runtime_database):
    schema = os.environ["TARGET_DB_SCHEMA"]
    identity = uuid4()
    with pytest.raises(psycopg.errors.RaiseException, match="outside delivery month"):
        with runtime_database.transaction():
            runtime_database.execute(
                f'INSERT INTO "{schema}".staged_order '
                "(delivery_id, order_key, order_date, declared_total) VALUES (%s, %s, %s, %s)",
                (identity, 1, date(1995, 10, 1), Decimal("10.00")),
            )
            execute(
                runtime_database,
                "sql/register_delivery.sql",
                {
                    "delivery_id": identity,
                    "reporting_month": date(1995, 9, 1),
                    "input_digest": "test-input",
                    "execution_digest": "test-contract",
                },
            )
    assert state(runtime_database) == (None, 0, 0)


def test_unregistered_staging_cannot_commit(runtime_database):
    schema = os.environ["TARGET_DB_SCHEMA"]
    with connect_target(autocommit=True) as publisher:
        with pytest.raises(psycopg.errors.ForeignKeyViolation):
            with publisher.transaction():
                publisher.execute(
                    f'INSERT INTO "{schema}".staged_order '
                    "(delivery_id, order_key, order_date, declared_total) VALUES (%s, %s, %s, %s)",
                    (uuid4(), 1, date(1995, 9, 1), Decimal("10.00")),
                )
    assert state(runtime_database) == (None, 0, 0)


def test_reconciliation_evidence_is_scoped_and_not_used_for_other_rules(
    runtime_database, source_state
):
    first = prepare_delivery(request())
    execute(source_state, "deploy/sql/apply_total_change.sql")
    second = prepare_delivery(request("faulty"))
    empty = prepare_delivery(request("empty", "2100-01"))
    empty_decision = validate_as_validator(request("empty", "2100-01"))
    assert empty_decision["status"] == "held"
    assert empty_decision["evidence"]["failed_rules"] == [{"rule": "nonempty"}]
    assert empty_decision["evidence"]["checked_orders"] is None
    _, contract = load_contract()
    bind_contract(contract, first["delivery_id"])
    failed_reconciliation = SimpleNamespace(
        checks=[SimpleNamespace(qualityId="order-charge-match", result="failed")]
    )
    failed_other = SimpleNamespace(
        checks=[SimpleNamespace(qualityId="future-rule", result="failed")]
    )
    with connect_target(
        autocommit=True,
        row_factory=dict_row,
        user=os.environ["TARGET_VALIDATOR_USER"],
        password=os.environ["TARGET_VALIDATOR_PASSWORD"],
    ) as target:
        clean = failure_evidence(target, first, failed_reconciliation, contract)
        unrelated = failure_evidence(target, second, failed_other, contract)
        _, empty_contract = load_contract()
        bind_contract(empty_contract, empty["delivery_id"])
        no_orders = failure_evidence(target, empty, failed_reconciliation, empty_contract)
    assert clean["checked_orders"] == 176
    assert clean["failed_orders"] == 0
    assert clean["failure_rate"] == 0
    assert clean["examples"] == []
    assert clean["evidence_available"] is True
    assert unrelated["checked_orders"] is None
    assert unrelated["failed_orders"] is None
    assert unrelated["failed_rules"] == [{"rule": "future-rule"}]
    assert unrelated["evidence_available"] is False
    assert no_orders["checked_orders"] == 0
    assert no_orders["failed_orders"] == 0
    assert no_orders["failure_rate"] is None
    assert no_orders["examples"] == []


def test_changed_contract_predicate_changes_check_and_evidence(
    runtime_database, source_state, tmp_path
):
    execute(source_state, "deploy/sql/apply_total_change.sql")
    contract_path = tmp_path / "orders.yaml"
    contract_path.write_text(
        CONTRACT_PATH.read_text().replace(
            "WHERE missing_lines\n                 OR declared_total "
            "IS DISTINCT FROM calculated_total",
            "WHERE missing_lines AND order_key % 1 = 0",
        )
    )
    incoming = request()
    prepared = prepare_delivery(incoming, contract_path=contract_path)
    assert validate_as_validator(incoming, contract_path)["status"] == "validated"
    _, contract = load_contract(contract_path)
    bind_contract(contract, prepared["delivery_id"])
    report = SimpleNamespace(
        checks=[SimpleNamespace(qualityId="order-charge-match", result="failed")]
    )
    with connect_target(
        autocommit=True,
        row_factory=dict_row,
        user=os.environ["TARGET_VALIDATOR_USER"],
        password=os.environ["TARGET_VALIDATOR_PASSWORD"],
    ) as target:
        evidence = failure_evidence(target, prepared, report, contract)
    assert evidence["checked_orders"] == 176
    assert evidence["failed_orders"] == 0


def test_evidence_sql_failure_preserves_held_rule_ids(
    runtime_database, source_state, monkeypatch, caplog
):
    execute(source_state, "deploy/sql/apply_total_change.sql")

    def broken_evidence(*_):
        return sql.SQL(
            "SELECT 1 / 0 WHERE %(delivery_id)s::uuid IS NOT NULL AND %(example_limit)s > 0"
        )

    monkeypatch.setattr(validation, "evidence_statement", broken_evidence)
    held = run_delivery(request())
    assert held["status"] == "held"
    assert held["evidence"]["failed_rules"] == [{"rule": "order-charge-match"}]
    assert held["evidence"]["checked_orders"] is None
    assert held["evidence"]["evidence_available"] is False
    assert "rule order-charge-match (DivisionByZero)" in caplog.text
    assert state(runtime_database)[0] is None


def test_public_cannot_connect_to_target_database(runtime_database):
    role = f"ukeire_probe_{uuid4().hex}"
    password = "probe-only"
    with connect_store_admin(autocommit=True) as admin:
        admin.execute(
            sql.SQL("CREATE ROLE {} LOGIN PASSWORD %s").format(sql.Identifier(role)),
            (password,),
        )
        try:
            with pytest.raises(psycopg.OperationalError, match="permission denied for database"):
                with psycopg.connect(
                    host=os.environ["TARGET_DB_HOST"],
                    port=os.environ["TARGET_DB_PORT"],
                    dbname=os.environ["TARGET_DB_NAME"],
                    user=role,
                    password=password,
                ):
                    pass
        finally:
            admin.execute(sql.SQL("DROP ROLE {}").format(sql.Identifier(role)))


def test_delayed_valid_observation_cannot_replace_newer_one(runtime_database, source_state):
    earlier = request("earlier")
    later = request("later")
    first = prepare_delivery(earlier)
    execute(source_state, "deploy/sql/apply_total_change.sql")
    execute(source_state, "deploy/sql/apply_line_change.sql")
    second = prepare_delivery(later)
    assert validate_as_validator(earlier)["status"] == "validated"
    assert validate_as_validator(later)["status"] == "validated"
    assert publish_delivery(later)["publication_changed"] is True
    stale = publish_delivery(earlier)
    assert stale["status"] == "stale"
    assert stale["publication_changed"] is False
    assert first["observation_sequence"] < second["observation_sequence"]
    assert state(runtime_database)[0] == second["delivery_id"]


def test_validator_cannot_publish(runtime_database, monkeypatch):
    first = request()
    prepared = prepare_delivery(first)
    with monkeypatch.context() as environment:
        environment.setenv("TARGET_DB_USER", os.environ["TARGET_VALIDATOR_USER"])
        environment.setenv("TARGET_DB_PASSWORD", os.environ["TARGET_VALIDATOR_PASSWORD"])
        with connect_target(autocommit=True) as validator:
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                execute(validator, "sql/publish.sql", {"delivery_id": prepared["delivery_id"]})
    assert validate_as_validator(first)["status"] == "validated"
    assert publish_delivery(first)["status"] == "published"


def test_source_reader_cannot_read_pristine_reference(source_database):
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        source_database.execute("SELECT order_key FROM tpch_raw.orders LIMIT 1")


def test_source_snapshot_starts_after_target_lock(runtime_database, source_state, monkeypatch):
    longer_lock_wait(monkeypatch)
    blocker = connect_target(autocommit=True)
    try:
        delivery._lock(blocker)
        with ThreadPoolExecutor(max_workers=1) as workers:
            pending = workers.submit(prepare_delivery, request())
            wait_for_advisory_waiter()
            execute(source_state, "deploy/sql/apply_total_change.sql")
            blocker.close()
            prepared = pending.result(timeout=20)
        assert validate_as_validator(request())["status"] == "held"
        assert prepared["delivery_created"] is True
    finally:
        blocker.close()


def test_serialized_observations_keep_last_known_good(runtime_database, source_state, monkeypatch):
    longer_lock_wait(monkeypatch)
    captured = Event()
    release = Event()
    original_digest = delivery.source_digest

    def pause_after_digest(*args):
        digest = original_digest(*args)
        if not captured.is_set():
            captured.set()
            if not release.wait(10):
                raise TimeoutError("Source capture barrier was not released")
        return digest

    monkeypatch.setattr(delivery, "source_digest", pause_after_digest)
    first = request("earlier")
    second = request("later")
    with ThreadPoolExecutor(max_workers=2) as workers:
        try:
            earlier = workers.submit(prepare_delivery, first)
            assert captured.wait(10)
            execute(source_state, "deploy/sql/apply_total_change.sql")
            later = workers.submit(prepare_delivery, second)
            wait_for_advisory_waiter()
        finally:
            release.set()
        old_delivery = earlier.result(timeout=20)
        new_delivery = later.result(timeout=20)
    assert old_delivery["observation_sequence"] < new_delivery["observation_sequence"]
    assert validate_as_validator(second)["status"] == "held"
    assert validate_as_validator(first)["status"] == "validated"
    assert publish_delivery(first)["publication_changed"] is True
    assert state(runtime_database)[0] == old_delivery["delivery_id"]


def test_lock_contention_does_not_register_delivery(runtime_database, monkeypatch):
    blocker = connect_target(autocommit=True)
    first = request()
    try:
        delivery._lock(blocker)
        with monkeypatch.context() as patched:
            patched.setenv("PGOPTIONS", "-c lock_timeout=200 -c statement_timeout=1000")

            def unexpected_source(**_):
                raise AssertionError("Source read began before target lock")

            patched.setattr(delivery, "connect_source", unexpected_source)
            with pytest.raises(psycopg.errors.LockNotAvailable):
                prepare_delivery(first)
        assert state(runtime_database) == (None, 0, 0)
    finally:
        blocker.close()
    assert prepare_delivery(first)["delivery_created"] is True
