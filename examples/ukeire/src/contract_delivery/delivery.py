import os
from datetime import UTC, datetime

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from contract_delivery.models import DeliveryRequest, Snapshot
from contract_delivery.store import connect_source, connect_target, execute, source_digest, stage
from contract_delivery.validation import (
    CONTRACT_PATH,
    decision,
    failure_evidence,
    load_active_contract,
    validate,
)


def _lock(target):
    execute(target, "sql/lock.sql", {"lock_scope": os.environ["TARGET_DB_SCHEMA"]})


def _registered(target, request, contract_path):
    identity = request.delivery_id
    contract_digest, contract = load_active_contract(contract_path, request)
    result = execute(target, "sql/get_delivery.sql", {"delivery_id": identity}).fetchone()
    if result is None:
        raise ValueError("Prepare candidate before validation or publication")
    if (
        result["reporting_month"] != request.month_start
        or result["candidate_revision"] != request.candidate_revision
    ):
        raise ValueError("Candidate identity conflicts with reporting period or revision")
    if result["contract_digest"] != contract_digest:
        raise ValueError("Candidate identity conflicts with contract")
    return contract, result


def prepare_candidate(
    request: DeliveryRequest,
    snapshot: Snapshot,
    *,
    contract_path=CONTRACT_PATH,
):
    contract_digest, _ = load_active_contract(contract_path)
    identity = request.delivery_id
    source_snapshot_at = snapshot.source_snapshot_at
    if not isinstance(source_snapshot_at, datetime) or source_snapshot_at.utcoffset() is None:
        raise ValueError("Source snapshot timestamp must include timezone")
    source_snapshot_at = source_snapshot_at.astimezone(UTC)
    sources = (snapshot.orders_schema, snapshot.items_schema)
    period = (request.month_start, request.next_month_start)
    with (
        connect_source(autocommit=True, row_factory=dict_row) as source,
        connect_target(autocommit=True, row_factory=dict_row) as target,
    ):
        source.isolation_level = psycopg.IsolationLevel.REPEATABLE_READ
        target.isolation_level = psycopg.IsolationLevel.REPEATABLE_READ
        _lock(target)
        with source.transaction(), target.transaction():
            input_digest = source_digest(source, sources, *period)
            existing = execute(target, "sql/get_delivery.sql", {"delivery_id": identity}).fetchone()
            if existing:
                incoming = {
                    "reporting_month": request.month_start,
                    "candidate_revision": request.candidate_revision,
                    "source_snapshot_at": source_snapshot_at,
                    "input_digest": input_digest,
                    "contract_digest": contract_digest,
                }
                conflicts = [field for field, value in incoming.items() if existing[field] != value]
                if conflicts:
                    raise ValueError(
                        f"Delivery {identity} differs from stored fields: {', '.join(conflicts)}"
                    )
                return existing
            stage(source, target, identity, sources, *period)
            outside = execute(
                target,
                "sql/out_of_month.sql",
                {
                    "delivery_id": identity,
                    "month_start": period[0],
                    "next_month_start": period[1],
                },
            ).fetchone()["outside_count"]
            if outside:
                raise ValueError("Staged order outside reporting month")
            return execute(
                target,
                "sql/register_delivery.sql",
                {
                    "delivery_id": identity,
                    "reporting_month": period[0],
                    "candidate_revision": request.candidate_revision,
                    "snapshot_name": snapshot.name,
                    "source_snapshot_at": source_snapshot_at,
                    "input_digest": input_digest,
                    "contract_digest": contract_digest,
                },
            ).fetchone()


def validate_candidate(request: DeliveryRequest, contract_path=CONTRACT_PATH):
    with connect_target(autocommit=True, row_factory=dict_row) as target:
        _lock(target)
        contract, existing = _registered(target, request, contract_path)
        if existing["status"] != "pending":
            return existing
        report = validate(contract)
        status = decision(report, contract)
        evidence = failure_evidence(target, existing, report) if status == "held" else None
        with target.transaction():
            return execute(
                target,
                "sql/record_decision.sql",
                {
                    "delivery_id": existing["delivery_id"],
                    "status": status,
                    "report": Jsonb(report.model_dump(mode="json")),
                    "evidence": Jsonb(evidence) if evidence is not None else None,
                },
            ).fetchone()


def publish_candidate(request: DeliveryRequest, contract_path=CONTRACT_PATH):
    with connect_target(autocommit=True, row_factory=dict_row) as target:
        _lock(target)
        _, existing = _registered(target, request, contract_path)
        if existing["status"] != "validated":
            return existing
        if not isinstance(existing["report"], dict) or existing["report"].get("result") != "passed":
            raise ValueError("Validated delivery lacks passed report")
        identity = existing["delivery_id"]
        with target.transaction():
            published = execute(
                target,
                "sql/publish.sql",
                {"delivery_id": identity},
            ).fetchone()
            status = "published" if published else "stale"
            return execute(
                target,
                "sql/update_status.sql",
                {"delivery_id": identity, "status": status},
            ).fetchone()
