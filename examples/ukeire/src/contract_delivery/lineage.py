import logging
import os
from datetime import UTC, datetime
from uuid import UUID, uuid5

from openlineage.client import OpenLineageClient
from openlineage.client.event_v2 import (
    InputDataset,
    Job,
    OutputDataset,
    Run,
    RunEvent,
    RunState,
)
from openlineage.client.generated.execution_parameters_run import (
    ExecutionParameter,
    ExecutionParametersRunFacet,
)
from openlineage.client.generated.parent_run import Job as ParentJob
from openlineage.client.generated.parent_run import ParentRunFacet
from openlineage.client.generated.parent_run import Run as ParentRun
from psycopg.rows import dict_row

from contract_delivery.delivery import delivery_id
from contract_delivery.fixture import sources_for_revision
from contract_delivery.store import connect_target, execute

PRODUCER = "https://github.com/nebari-dev/data-engineering-pack"


def _dataset(role, schema, table, kind):
    return kind(
        namespace=f"postgres://{os.environ[f'{role}_DB_HOST']}:{os.environ[f'{role}_DB_PORT']}",
        name=f"{os.environ[f'{role}_DB_NAME']}.{schema}.{table}",
    )


def _candidate(kind):
    schema = os.environ["TARGET_DB_SCHEMA"]
    return [
        _dataset("TARGET", schema, table, kind) for table in ("staged_order", "staged_lineitem")
    ]


def _current_publication(request, result):
    with connect_target(row_factory=dict_row) as connection:
        current = execute(
            connection,
            "sql/get_publication.sql",
            {"reporting_month": request.month_start},
        ).fetchone()
    return current is not None and current["delivery_id"] == result["delivery_id"]


class LineageRun:
    def __init__(self, command, request):
        self.command = command
        self.request = request
        parent_id = os.environ.get("OPENLINEAGE_PARENT_ID")
        if parent_id and not os.environ.get("OPENLINEAGE_URL"):
            raise ValueError("OPENLINEAGE_URL is required for Airflow lineage")
        self.client = (
            OpenLineageClient(
                config={
                    "transport": {
                        "type": "http",
                        "url": os.environ["OPENLINEAGE_URL"],
                        "endpoint": os.environ.get("OPENLINEAGE_ENDPOINT", "api/v1/lineage"),
                        "timeout": 2.0,
                        "retry": {"total": 1, "respect_retry_after_header": False},
                        "auth": (
                            {"type": "api_key", "apiKey": os.environ["OPENLINEAGE_API_KEY"]}
                            if "OPENLINEAGE_API_KEY" in os.environ
                            else {}
                        ),
                    }
                }
            )
            if parent_id
            else None
        )
        if self.client is None:
            return
        namespace, job_name, run_id = parent_id.rsplit("/", 2)
        parent_uuid = UUID(run_id)
        self.job = Job(namespace="ukeire", name=f"orders.{command}")
        self.run = Run(
            runId=str(uuid5(parent_uuid, "ukeire")),
            facets={
                "parent": ParentRunFacet(
                    run=ParentRun(runId=run_id),
                    job=ParentJob(namespace=namespace, name=job_name),
                ),
                "executionParameters": ExecutionParametersRunFacet(
                    parameters=[
                        ExecutionParameter(key="reporting_month", value=request.reporting_month),
                        ExecutionParameter(
                            key="candidate_revision", value=str(request.candidate_revision)
                        ),
                        ExecutionParameter(
                            key="delivery_id",
                            value=str(
                                delivery_id(request.reporting_month, request.candidate_revision)
                            ),
                        ),
                    ]
                ),
            },
        )

    def _emit(self, state, inputs=(), outputs=(), run=None):
        if self.client is None:
            return
        self.client.emit(
            RunEvent(
                eventType=state,
                eventTime=datetime.now(UTC).isoformat(),
                run=run or self.run,
                job=self.job,
                producer=PRODUCER,
                inputs=list(inputs),
                outputs=list(outputs),
            )
        )

    def start(self):
        self._emit(RunState.START)

    def finish(self, state, result=None):
        if self.client is None:
            return
        if result is None:
            self._emit(state)
            return
        run = self.run
        try:
            if snapshot_at := result.get("source_snapshot_at"):
                run = Run(
                    runId=self.run.runId,
                    facets=self.run.facets
                    | {
                        "executionParameters": ExecutionParametersRunFacet(
                            parameters=[
                                *self.run.facets["executionParameters"].parameters,
                                ExecutionParameter(
                                    key="source_snapshot_at",
                                    value=snapshot_at.astimezone(UTC).isoformat(),
                                ),
                            ]
                        )
                    },
                )
            inputs = []
            outputs = []
            if self.command == "prepare":
                orders_schema, lines_schema = sources_for_revision(self.request.candidate_revision)
                inputs = [
                    _dataset("SOURCE", orders_schema, "orders", InputDataset),
                    _dataset("SOURCE", lines_schema, "lineitem", InputDataset),
                ]
                if state == RunState.COMPLETE:
                    outputs = _candidate(OutputDataset)
            else:
                inputs = _candidate(InputDataset)
                if (
                    self.command == "publish"
                    and state == RunState.COMPLETE
                    and result["status"] == "published"
                    and _current_publication(self.request, result)
                ):
                    schema = os.environ["TARGET_DB_SCHEMA"]
                    outputs = [
                        _dataset("TARGET", schema, table, OutputDataset)
                        for table in ("accepted_order", "accepted_lineitem")
                    ]
        except Exception:
            logging.getLogger(__name__).exception("OpenLineage datasets unavailable")
            inputs, outputs = (), ()
        self._emit(state, inputs, outputs, run)
