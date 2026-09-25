import os
import re
from datetime import date
from hashlib import sha256
from uuid import NAMESPACE_URL, uuid5

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field, model_validator

from contract_delivery.fixture import snapshot_for_revision
from contract_delivery.store import connect_source, connect_target, execute, source_digest, stage
from contract_delivery.validation import (
    CONTRACT_PATH,
    decision,
    failure_evidence,
    load_active_contract,
    validate,
)


class DeliveryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    reporting_month: str
    candidate_revision: int = Field(ge=0, le=2**31 - 1, strict=True)
    expected_revision: int | None = Field(ge=0, strict=True)

    @model_validator(mode="after")
    def valid_period_and_predecessor(self):
        if not re.fullmatch(r"[0-9]{4}-(0[1-9]|1[0-2])", self.reporting_month):
            raise ValueError("reporting_month must be YYYY-MM")
        month = date.fromisoformat(f"{self.reporting_month}-01")
        if month.year == 9999 and month.month == 12:
            raise ValueError("reporting_month cannot be final representable month")
        if self.expected_revision is not None and self.expected_revision >= self.candidate_revision:
            raise ValueError("expected_revision must precede candidate_revision")
        return self

    @property
    def month_start(self):
        return date.fromisoformat(f"{self.reporting_month}-01")

    @property
    def next_month_start(self):
        month = self.month_start
        return date(month.year + (month.month == 12), month.month % 12 + 1, 1)


def delivery_id(reporting_month, candidate_revision):
    return uuid5(
        NAMESPACE_URL,
        f"urn:openteams:order-contract:{reporting_month}:{candidate_revision}",
    )


def _lock(target):
    execute(target, "sql/lock.sql", {"lock_scope": os.environ["TARGET_DB_SCHEMA"]})


def _registered(target, request, contract_path):
    identity = delivery_id(request.reporting_month, request.candidate_revision)
    contract_text, contract = load_active_contract(contract_path, request)
    result = execute(target, "sql/get_delivery.sql", {"delivery_id": identity}).fetchone()
    if result is None:
        raise ValueError("Prepare candidate before validation or publication")
    predecessor = (
        delivery_id(request.reporting_month, request.expected_revision)
        if request.expected_revision is not None
        else None
    )
    if (
        result["reporting_month"] != request.month_start
        or result["candidate_revision"] != request.candidate_revision
        or result["expected_predecessor_id"] != predecessor
    ):
        raise ValueError("Candidate identity conflicts with reporting period or predecessor")
    if result["contract_digest"] != sha256(contract_text.encode()).hexdigest():
        raise ValueError("Candidate identity conflicts with contract")
    return contract, result


def prepare_candidate(request: DeliveryRequest, contract_path=CONTRACT_PATH):
    contract_text, _ = load_active_contract(contract_path)
    contract_digest = sha256(contract_text.encode()).hexdigest()
    identity = delivery_id(request.reporting_month, request.candidate_revision)
    predecessor_id = (
        delivery_id(request.reporting_month, request.expected_revision)
        if request.expected_revision is not None
        else None
    )
    snapshot = snapshot_for_revision(request.candidate_revision)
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
                if existing["expected_predecessor_id"] != predecessor_id:
                    raise ValueError("Candidate identity conflicts with expected predecessor")
                if (
                    existing["reporting_month"] != request.month_start
                    or existing["candidate_revision"] != request.candidate_revision
                    or existing["input_digest"] != input_digest
                    or existing["contract_digest"] != contract_digest
                ):
                    raise ValueError("Candidate identity conflicts with input or contract")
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
            execute(target, "sql/ensure_publication.sql", {"reporting_month": period[0]})
            return execute(
                target,
                "sql/register_delivery.sql",
                {
                    "delivery_id": identity,
                    "reporting_month": period[0],
                    "candidate_revision": request.candidate_revision,
                    "snapshot_name": snapshot.name,
                    "expected_predecessor_id": predecessor_id,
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
        identity = existing["delivery_id"]
        predecessor_id = existing["expected_predecessor_id"]
        with target.transaction():
            published = execute(
                target,
                "sql/publish.sql",
                {
                    "reporting_month": request.month_start,
                    "delivery_id": identity,
                    "predecessor": predecessor_id,
                },
            ).fetchone()
            if published:
                status = "published"
            else:
                current = execute(
                    target,
                    "sql/get_publication.sql",
                    {"reporting_month": request.month_start},
                ).fetchone()["delivery_id"]
                if current is None and predecessor_id is not None:
                    return existing
                status = "conflict"
            return execute(
                target,
                "sql/update_status.sql",
                {"delivery_id": identity, "status": status},
            ).fetchone()
