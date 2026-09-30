import logging
import os
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import cast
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

from contract_delivery.models import DeliveryRequest, DeliveryRow

PRODUCER = "https://github.com/nebari-dev/data-engineering-pack"


def _dataset[DatasetT: InputDataset | OutputDataset](
    role: str, schema: str, table: str, kind: type[DatasetT]
) -> DatasetT:
    return cast(
        DatasetT,
        kind(
            namespace=f"postgres://{os.environ[f'{role}_DB_HOST']}:{os.environ[f'{role}_DB_PORT']}",
            name=f"{os.environ[f'{role}_DB_NAME']}.{schema}.{table}",
        ),
    )


def _staged[DatasetT: InputDataset | OutputDataset](kind: type[DatasetT]) -> list[DatasetT]:
    schema = os.environ["TARGET_DB_SCHEMA"]
    return [
        _dataset("TARGET", schema, table, kind) for table in ("staged_order", "staged_lineitem")
    ]


class LineageRun:
    def __init__(self, command: str, request: DeliveryRequest) -> None:
        self.command = command
        parent_id = os.environ.get("OPENLINEAGE_PARENT_ID")
        if not parent_id:
            self.client = None
            return
        if not os.environ.get("OPENLINEAGE_URL"):
            raise ValueError("OPENLINEAGE_URL is required for Airflow lineage")
        self.client = OpenLineageClient(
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
        namespace, job_name, run_id = parent_id.rsplit("/", 2)
        parent_uuid = UUID(run_id)
        self.job = Job(namespace="ukeire", name=f"orders.{command}")
        self.parameters = [
            ExecutionParameter(key="reporting_month", value=request.reporting_month),
            ExecutionParameter(key="airflow_instance_id", value=str(request.airflow_instance_id)),
            ExecutionParameter(key="request_key", value=request.request_key),
        ]
        self.run = Run(
            runId=str(uuid5(parent_uuid, "ukeire")),
            facets={
                "parent": ParentRunFacet(
                    run=ParentRun(runId=run_id),
                    job=ParentJob(namespace=namespace, name=job_name),
                ),
                "executionParameters": ExecutionParametersRunFacet(parameters=self.parameters),
            },
        )

    def _emit(
        self,
        state: RunState,
        inputs: Sequence[InputDataset] = (),
        outputs: Sequence[OutputDataset] = (),
        run: Run | None = None,
    ) -> None:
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

    def start(self) -> None:
        self._emit(RunState.START)

    def finish(
        self,
        state: RunState,
        result: DeliveryRow | None = None,
        effects: dict[str, bool] | None = None,
    ) -> None:
        if self.client is None:
            return
        if result is None:
            self._emit(state)
            return
        effects = effects or {}
        run = self.run
        try:
            details = [
                ExecutionParameter(key="delivery_id", value=str(result["delivery_id"])),
                ExecutionParameter(
                    key="observation_sequence", value=str(result["observation_sequence"])
                ),
                ExecutionParameter(key="registered_at", value=result["registered_at"].isoformat()),
            ]
            details.extend(
                ExecutionParameter(key=key, value=str(value).lower())
                for key, value in effects.items()
            )
            run = Run(
                runId=self.run.runId,
                facets=(self.run.facets or {})
                | {
                    "executionParameters": ExecutionParametersRunFacet(
                        parameters=[*self.parameters, *details]
                    )
                },
            )
            inputs = []
            outputs = []
            if self.command == "prepare":
                if effects.get("source_read"):
                    schema = os.environ["SOURCE_DB_SCHEMA"]
                    inputs = [
                        _dataset("SOURCE", schema, "orders", InputDataset),
                        _dataset("SOURCE", schema, "lineitem", InputDataset),
                    ]
                if state == RunState.COMPLETE and effects.get("delivery_created"):
                    outputs = _staged(OutputDataset)
            else:
                inputs = _staged(InputDataset)
                if (
                    self.command == "publish"
                    and state == RunState.COMPLETE
                    and effects.get("publication_changed")
                ):
                    schema = os.environ["TARGET_DB_SCHEMA"]
                    outputs = [
                        _dataset("TARGET", schema, table, OutputDataset)
                        for table in ("accepted_order", "accepted_lineitem")
                    ]
        except Exception:
            logging.getLogger(__name__).exception("OpenLineage datasets unavailable")
            inputs, outputs = [], []
        self._emit(state, inputs, outputs, run)
