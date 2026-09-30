import json
import logging
import os
from collections import Counter
from hashlib import sha256
from importlib.metadata import version
from pathlib import Path
from typing import Any
from uuid import UUID

from datacontract.data_contract import DataContract
from datacontract.model.run import Run
from open_data_contract_standard.model import OpenDataContractStandard
from psycopg import Connection
from psycopg.rows import dict_row

from contract_delivery.models import DeliveryRow, DeliveryStatus
from contract_delivery.sql_evidence import (
    DELIVERY_TOKEN,
    EXAMPLE_LIMIT,
    RULE_ID,
    evidence_statement,
    has_delivery_binding,
    reconciliation_ctes,
)
from contract_delivery.store import ROOT, connect_target, execute

CONTRACT_PATH = ROOT / "contracts/orders.yaml"
REQUIRED_RULES = {"nonempty", RULE_ID}


def quality_ids(contract: OpenDataContractStandard) -> set[str]:
    ids = [quality.id for model in contract.schema_ or [] for quality in model.quality or []]
    counts = Counter(ids)
    problems = []
    if not all(ids):
        problems.append("Quality rule ID is empty")
    duplicates = sorted(rule_id for rule_id, count in counts.items() if rule_id and count > 1)
    if duplicates:
        problems.append(f"Duplicate quality IDs: {', '.join(duplicates)}")
    missing = sorted(REQUIRED_RULES - counts.keys())
    if missing:
        problems.append(f"Missing required quality IDs: {', '.join(missing)}")
    if problems:
        raise ValueError(". ".join(problems))
    return {rule_id for rule_id in counts if rule_id is not None}


def contract_server(contract: OpenDataContractStandard) -> str:
    servers = contract.servers or []
    if len(servers) != 1 or not servers[0].server:
        raise ValueError("Contract must define exactly one named server")
    return servers[0].server


def contract_fingerprint(contract: OpenDataContractStandard) -> str:
    definition = contract.model_dump(
        mode="json", by_alias=True, exclude_none=True, exclude={"name", "description"}
    )
    for model in definition.get("schema", []):
        model.pop("description", None)
        for rule in model.get("quality", []):
            rule.pop("name", None)
            rule.pop("description", None)
    canonical = json.dumps(definition, sort_keys=True, separators=(",", ":"))
    return sha256(canonical.encode()).hexdigest()


def load_contract(contract_path: Path = CONTRACT_PATH) -> tuple[str, OpenDataContractStandard]:
    contract = DataContract(
        data_contract_str=contract_path.read_text(),
        inline_references=False,
    ).get_data_contract()
    if contract.status != "active":
        raise ValueError("Contract status must be active")
    contract_server(contract)
    try:
        quality_ids(contract)
    except ValueError as error:
        raise ValueError(f"{contract_path}: {error}") from error
    for model in contract.schema_ or []:
        for rule in model.quality or []:
            if rule.query is not None and rule.type != "sql":
                raise ValueError(f"{contract_path}: Query rule {rule.id} must have type sql")
            if rule.type == "sql" and not has_delivery_binding(rule.query or ""):
                raise ValueError(
                    f"{contract_path}: SQL quality rule {rule.id} needs {DELIVERY_TOKEN}"
                )
            if rule.id == RULE_ID:
                try:
                    reconciliation_ctes(rule.query or "", require_placeholder=True)
                except ValueError as error:
                    raise ValueError(f"{contract_path}: {error}") from error
    fingerprint = contract_fingerprint(contract)
    return fingerprint, contract


def bind_contract(
    contract: OpenDataContractStandard, delivery_id: UUID
) -> OpenDataContractStandard:
    for model in contract.schema_ or []:
        for rule in model.quality or []:
            if rule.query is not None:
                rule.query = rule.query.replace(DELIVERY_TOKEN, str(delivery_id))
    return contract


def execution_digest(
    connection: Connection[dict[str, Any]], contract_fingerprint_value: str
) -> str:
    components = execute(
        connection,
        "sql/execution_components.sql",
        {"target_schema": os.environ["TARGET_DB_SCHEMA"]},
    ).fetchall()
    if not any(row["component"] == "function" for row in components):
        raise ValueError("Target gate functions are not installed")
    for table in ("staged_order", "staged_lineitem"):
        if not any(
            row["component"] == "column" and row["component_name"].startswith(f"{table}.")
            for row in components
        ):
            raise ValueError(f"{table} is not installed")
    definition = {
        "contract": contract_fingerprint_value,
        "validator": version("datacontract-cli"),
        "components": [
            (row["component"], row["component_name"], row["definition"]) for row in components
        ],
    }
    canonical = json.dumps(definition, sort_keys=True, separators=(",", ":"))
    return sha256(canonical.encode()).hexdigest()


def validate(contract: OpenDataContractStandard) -> Run:
    return DataContract(
        data_contract=contract,
        server=contract_server(contract),
        check_categories={"quality"},
    ).test()


def decision(report: Run, contract: OpenDataContractStandard) -> DeliveryStatus:
    checks = report.checks or []
    reported_ids = [check.qualityId for check in checks]
    expected_ids = quality_ids(contract)
    if (
        report.server != contract_server(contract)
        or report.filters is not None
        or report.dataContractId != contract.id
        or report.dataContractVersion != contract.version
        or report.dryRun
        or len(reported_ids) != len(expected_ids)
        or set(reported_ids) != expected_ids
        or any(check.category != "quality" for check in checks)
        or any(check.result not in ("passed", "failed") for check in checks)
    ):
        return "pending"
    failed = any(check.result == "failed" for check in checks)
    expected_result = "failed" if failed else "passed"
    if report.result != expected_result:
        return "pending"
    return "held" if failed else "validated"


def failure_evidence(
    delivery: DeliveryRow,
    report: Run,
    contract: OpenDataContractStandard,
) -> dict[str, object]:
    failed_rules = [
        {"rule": check.qualityId} for check in report.checks or [] if check.result == "failed"
    ]
    unavailable: dict[str, object] = {
        "checked_orders": None,
        "failed_orders": None,
        "failure_rate": None,
        "failed_rules": failed_rules,
        "examples": [],
        "evidence_rule": RULE_ID,
        "evidence_available": False,
        "evidence_query_digest": None,
    }
    if not any(item["rule"] == RULE_ID for item in failed_rules):
        return unavailable
    try:
        rule_query = next(
            rule.query
            for model in contract.schema_ or []
            for rule in model.quality or []
            if rule.id == RULE_ID
        )
        if rule_query is None:
            raise ValueError(f"{RULE_ID} has no SQL query")
        query = evidence_statement(rule_query, delivery["delivery_id"])
        with connect_target(
            user=os.environ["DATACONTRACT_POSTGRES_USERNAME"],
            password=os.environ["DATACONTRACT_POSTGRES_PASSWORD"],
            row_factory=dict_row,
        ) as reader:
            reader.read_only = True
            rows = reader.execute(
                query,
                {"delivery_id": delivery["delivery_id"], "example_limit": EXAMPLE_LIMIT},
            ).fetchall()
            query_text = query.as_string(reader)
        checked = rows[0]["checked_orders"]
        failed = rows[0]["failed_orders"]
        examples = [
            {
                "order_key": row["order_key"],
                "declared_total": str(row["declared_total"]),
                "calculated_total": (
                    str(row["calculated_total"]) if row["calculated_total"] is not None else None
                ),
                "discrepancy": str(row["discrepancy"]) if row["discrepancy"] is not None else None,
                "missing_lines": row["missing_lines"],
            }
            for row in rows
            if row["order_key"] is not None
        ]
        return {
            "checked_orders": checked,
            "failed_orders": failed,
            "failure_rate": failed / checked if checked else None,
            "failed_rules": failed_rules,
            "examples": examples,
            "evidence_rule": RULE_ID,
            "evidence_available": True,
            "evidence_query_digest": sha256(
                json.dumps(
                    {
                        "query": query_text,
                        "sqlglot": version("sqlglot"),
                        "example_limit": EXAMPLE_LIMIT,
                    },
                    sort_keys=True,
                ).encode()
            ).hexdigest(),
        }
    except Exception as error:
        logging.getLogger(__name__).warning(
            "Optional failure evidence unavailable for %s, rule %s (%s)",
            delivery["delivery_id"],
            RULE_ID,
            type(error).__name__,
        )
        return unavailable
