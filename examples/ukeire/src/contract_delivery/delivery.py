import os
from uuid import uuid4

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from contract_delivery.models import DeliveryRequest
from contract_delivery.store import connect_source, connect_target, execute, source_digest, stage
from contract_delivery.validation import (
    CONTRACT_PATH,
    bind_contract,
    decision,
    execution_digest,
    failure_evidence,
    load_contract,
    validate,
)


def _lock(target):
    execute(target, "sql/lock.sql", {"lock_scope": os.environ["TARGET_DB_SCHEMA"]})


def _binding(request):
    return {
        "airflow_instance_id": request.airflow_instance_id,
        "request_key": request.request_key,
        "reporting_month": request.month_start,
    }


def _bound_delivery(target, request, digest):
    result = execute(target, "sql/get_request_delivery.sql", _binding(request)).fetchone()
    if result and result["execution_digest"] != digest:
        raise ValueError("Registered delivery uses different executable contract")
    return result


def _registered(target, request, contract_path):
    fingerprint, contract = load_contract(contract_path)
    result = _bound_delivery(target, request, execution_digest(target, fingerprint))
    if result is None:
        raise ValueError("Prepare delivery before validation or publication")
    return contract, result


def _observe(source, target, request, digest):
    period = (request.month_start, request.next_month_start)
    schema = os.environ["SOURCE_DB_SCHEMA"]
    input_digest = source_digest(source, schema, *period)
    latest = execute(
        target,
        "sql/latest_delivery.sql",
        {"reporting_month": request.month_start},
    ).fetchone()
    if latest and (latest["input_digest"], latest["execution_digest"]) == (
        input_digest,
        digest,
    ):
        identity = latest["delivery_id"]
        created = False
        result = latest
    else:
        identity = uuid4()
        stage(source, target, identity, schema, *period)
        result = execute(
            target,
            "sql/register_delivery.sql",
            {
                "delivery_id": identity,
                "reporting_month": request.month_start,
                "input_digest": input_digest,
                "execution_digest": digest,
            },
        ).fetchone()
        created = True
    execute(
        target,
        "sql/bind_request.sql",
        _binding(request) | {"delivery_id": identity},
    )
    return result | {"delivery_created": created, "source_read": True}


def prepare_delivery(request: DeliveryRequest, *, contract_path=CONTRACT_PATH):
    fingerprint, _ = load_contract(contract_path)
    with connect_target(autocommit=True, row_factory=dict_row) as target:
        target.isolation_level = psycopg.IsolationLevel.REPEATABLE_READ
        _lock(target)
        with target.transaction():
            digest = execution_digest(target, fingerprint)
            existing = _bound_delivery(target, request, digest)
            if existing:
                return existing | {"delivery_created": False, "source_read": False}
            with connect_source(autocommit=True, row_factory=dict_row) as source:
                source.isolation_level = psycopg.IsolationLevel.REPEATABLE_READ
                with source.transaction():
                    return _observe(source, target, request, digest)


def validate_delivery(request: DeliveryRequest, contract_path=CONTRACT_PATH):
    with connect_target(autocommit=True, row_factory=dict_row) as target:
        _lock(target)
        contract, existing = _registered(target, request, contract_path)
        if existing["status"] != "pending":
            return existing
        bind_contract(contract, existing["delivery_id"])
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


def publish_delivery(request: DeliveryRequest, contract_path=CONTRACT_PATH):
    with connect_target(autocommit=True, row_factory=dict_row) as target:
        _lock(target)
        _, existing = _registered(target, request, contract_path)
        if existing["status"] != "validated":
            return existing | {"publication_changed": False}
        identity = existing["delivery_id"]
        with target.transaction():
            result = execute(
                target,
                "sql/publish.sql",
                {"delivery_id": identity},
            ).fetchone()
        return result | {"publication_changed": result["status"] == "published"}
