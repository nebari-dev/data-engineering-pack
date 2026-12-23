from types import SimpleNamespace
from uuid import uuid4

import pytest

from contract_delivery.delivery import prepare_delivery, publish_delivery, validate_delivery
from contract_delivery.models import DeliveryRequest
from contract_delivery.store import execute

pytest.importorskip("dagster")

import dagster as dg

import dagster_ukeire

pytestmark = pytest.mark.dagster

MONTH = "1995-09"


def orders_job():
    return dagster_ukeire.defs.resolve_job_def("ukeire_orders")


@pytest.fixture
def instance_id(monkeypatch):
    identity = uuid4()
    monkeypatch.setenv("UKEIRE_INSTANCE_ID", str(identity))
    return identity


def publication(database):
    return execute(
        database, "sql/current_publication.sql", {"reporting_month": f"{MONTH}-01"}
    ).fetchone()[0]


def test_dagster_retry_keeps_original_request(instance_id):
    original = str(uuid4())

    def request(run_id, root=None):
        run = SimpleNamespace(run_id=run_id, root_run_id=root)
        return dagster_ukeire.delivery_request(SimpleNamespace(run=run, partition_key=MONTH))

    assert request(original) == request(str(uuid4()), original)
    assert request(original) != request(str(uuid4()))


@pytest.mark.integration
def test_dagster_contract_blocks_publication(runtime_database, source_state, instance_id):
    job = orders_job()

    def run():
        return job.execute_in_process(partition_key=MONTH, raise_on_error=False)

    assert run().success
    initial = publication(runtime_database)
    execute(source_state, "deploy/sql/apply_total_change.sql")
    held = run()
    assert not held.success
    (check,) = held.get_asset_check_evaluations()
    assert not check.passed
    assert check.metadata["checked_orders"].value == 176
    assert check.metadata["failed_orders"].value == 1
    assert not held.asset_materializations_for_node("accepted_orders")
    assert publication(runtime_database) == initial
    execute(source_state, "deploy/sql/apply_line_change.sql")
    assert run().success
    corrected = publication(runtime_database)
    assert corrected != initial
    assert run().success
    assert publication(runtime_database) == corrected


@pytest.mark.integration
def test_superseded_delivery_passes_contract_without_materializing(
    runtime_database, source_state, instance_id
):
    older = DeliveryRequest(
        reporting_month=MONTH, instance_id=instance_id, request_key=str(uuid4())
    )
    prepare_delivery(older)
    assert validate_delivery(older)["status"] == "validated"
    execute(source_state, "deploy/sql/apply_total_change.sql")
    execute(source_state, "deploy/sql/apply_line_change.sql")
    job = orders_job()
    assert job.execute_in_process(partition_key=MONTH).success
    newer = publication(runtime_database)
    assert publish_delivery(older)["status"] == "stale"

    retry = job.execute_in_process(
        partition_key=MONTH, run_id=older.request_key, raise_on_error=False
    )
    (check,) = retry.get_asset_check_evaluations()
    assert check.passed
    assert check.metadata["status"].value == "stale"
    assert not retry.success
    assert not retry.asset_materializations_for_node("accepted_orders")
    assert publication(runtime_database) == newer


@pytest.mark.integration
def test_retry_after_commit_recovers_materialization(runtime_database, instance_id, monkeypatch):
    changes = []

    def interrupt_after_commit(request):
        delivery = publish_delivery(request)
        changes.append(delivery["publication_changed"])
        if len(changes) == 1:
            raise RuntimeError("Interrupted after commit")
        return delivery

    monkeypatch.setattr(dagster_ukeire, "publish_delivery", interrupt_after_commit)
    job = dg.reconstructable(orders_job)
    tags = dagster_ukeire.MONTHS.get_tags_for_partition_key(MONTH)
    with dg.instance_for_test() as instance:
        failed = dg.execute_job(job, instance=instance, tags=tags)
        assert not failed.success
        assert not failed.asset_materializations_for_node("accepted_orders")
        committed = publication(runtime_database)

        retry = dg.execute_job(
            job,
            instance=instance,
            tags=tags,
            reexecution_options=dg.ReexecutionOptions.from_failure(failed.run_id, instance),
        )
        assert retry.success
        (asset,) = retry.asset_materializations_for_node("accepted_orders")
        assert changes == [True, False]
        assert asset.tags["dagster/data_version"] == str(committed)
        assert publication(runtime_database) == committed
