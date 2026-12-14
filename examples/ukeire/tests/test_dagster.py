from types import SimpleNamespace
from uuid import uuid4

import pytest

from contract_delivery.store import execute

pytest.importorskip("dagster")

from dagster_ukeire import defs, delivery_request


def test_dagster_retry_keeps_original_request(monkeypatch):
    monkeypatch.setenv("UKEIRE_INSTANCE_ID", str(uuid4()))
    original = str(uuid4())

    def request(run_id, root=None):
        run = SimpleNamespace(run_id=run_id, root_run_id=root)
        return delivery_request(SimpleNamespace(run=run, partition_key="1995-09"))

    assert request(original) == request(str(uuid4()), original)
    assert request(original) != request(str(uuid4()))


@pytest.mark.integration
def test_dagster_contract_blocks_publication(runtime_database, source_admin_database, monkeypatch):
    monkeypatch.setenv("UKEIRE_INSTANCE_ID", str(uuid4()))
    job = defs.resolve_job_def("ukeire_orders")

    def run():
        return job.execute_in_process(partition_key="1995-09", raise_on_error=False)

    def published():
        return execute(
            runtime_database, "sql/current_publication.sql", {"reporting_month": "1995-09-01"}
        ).fetchone()[0]

    try:
        assert run().success
        initial = published()
        execute(source_admin_database, "deploy/sql/apply_total_change.sql")
        held = run()
        assert not held.success
        (check,) = held.get_asset_check_evaluations()
        assert not check.passed
        assert check.metadata["checked_orders"].value == 176
        assert check.metadata["failed_orders"].value == 1
        assert not held.asset_materializations_for_node("accepted_orders")
        assert published() == initial
        execute(source_admin_database, "deploy/sql/apply_line_change.sql")
        assert run().success
        corrected = published()
        assert corrected != initial
        assert run().success
        assert published() == corrected
    finally:
        execute(source_admin_database, "deploy/sql/reset_source.sql")
