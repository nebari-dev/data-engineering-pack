import os
from uuid import UUID

import dagster as dg

from contract_delivery.delivery import prepare_delivery, publish_delivery, validate_delivery
from contract_delivery.models import DeliveryRequest, DeliveryRow
from contract_delivery.store import connect_target, execute

MONTHS = dg.StaticPartitionsDefinition([f"1995-{month:02d}" for month in range(1, 13)])


def delivery_request(
    context: dg.AssetExecutionContext | dg.AssetCheckExecutionContext,
) -> DeliveryRequest:
    run = context.run
    # Dagster reexecution creates another run for the original delivery.
    return DeliveryRequest(
        reporting_month=context.partition_key,
        instance_id=UUID(os.environ["UKEIRE_INSTANCE_ID"]),
        request_key=run.root_run_id or run.run_id,
    )


def materialized(delivery: DeliveryRow) -> dg.MaterializeResult:
    identity = str(delivery["delivery_id"])
    return dg.MaterializeResult(
        data_version=dg.DataVersion(identity),
        metadata={"delivery_id": identity, "observation": delivery["observation_sequence"]},
    )


@dg.asset(partitions_def=MONTHS)
def staged_orders(context: dg.AssetExecutionContext) -> dg.MaterializeResult:
    return materialized(prepare_delivery(delivery_request(context)))


@dg.asset_check(asset=staged_orders, partitions_def=MONTHS, blocking=True)
def order_contract(context: dg.AssetCheckExecutionContext) -> dg.AssetCheckResult:
    delivery = validate_delivery(delivery_request(context))
    evidence = delivery["evidence"] or {}
    checked = evidence.get("checked_orders")
    failed = evidence.get("failed_orders")
    return dg.AssetCheckResult(
        passed=delivery["status"] in {"validated", "published"},
        metadata={
            "delivery_id": str(delivery["delivery_id"]),
            "status": delivery["status"],
            "checked_orders": checked if isinstance(checked, int) else None,
            "failed_orders": failed if isinstance(failed, int) else None,
        },
    )


@dg.asset(partitions_def=MONTHS, deps=[staged_orders])
def accepted_orders(context: dg.AssetExecutionContext) -> dg.MaterializeResult:
    request = delivery_request(context)
    delivery = publish_delivery(request)
    if not delivery["publication_changed"]:
        with connect_target() as target:
            current = execute(
                target, "sql/current_publication.sql", {"reporting_month": request.month_start}
            ).fetchone()
        if not current or current[0] != delivery["delivery_id"]:
            raise dg.Failure("Requested delivery is not current for this month")
    return materialized(delivery)


defs = dg.Definitions(
    assets=[staged_orders, accepted_orders],
    asset_checks=[order_contract],
    jobs=[dg.define_asset_job("ukeire_orders", executor_def=dg.in_process_executor)],
)
