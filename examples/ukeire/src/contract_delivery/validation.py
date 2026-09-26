import json
import logging
from collections import Counter
from hashlib import sha256
from pathlib import Path

from datacontract.data_contract import DataContract

from contract_delivery.store import execute

CONTRACT_PATH = Path(__file__).resolve().parents[2] / "contracts/orders.yaml"
REQUIRED_RULES = {"nonempty", "order-charge-match"}


def quality_ids(contract):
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
    return set(counts)


def contract_server(contract):
    servers = contract.servers or []
    if len(servers) != 1 or not servers[0].server:
        raise ValueError("Contract must define exactly one named server")
    return servers[0].server


def contract_fingerprint(contract):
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


def load_active_contract(contract_path=CONTRACT_PATH, request=None):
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
    # Fingerprint definition before binding monthly request values.
    fingerprint = contract_fingerprint(contract)
    if request is not None:
        for model in contract.schema_ or []:
            for rule in model.quality or []:
                if rule.query is not None:
                    rule.query = rule.query.replace(
                        "${REPORTING_MONTH}", request.month_start.isoformat()
                    ).replace("${CANDIDATE_REVISION}", str(request.candidate_revision))
    return fingerprint, contract


def validate(contract):
    return DataContract(
        data_contract=contract,
        server=contract_server(contract),
        check_categories={"quality"},
    ).test()


def decision(report, contract):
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


def failure_evidence(connection, candidate, report):
    try:
        counts = {
            check.qualityId: (check.diagnostics or {}).get("value") for check in report.checks or []
        }
        checked = counts.get("nonempty")
        failed = counts.get("order-charge-match")
        rows = execute(
            connection,
            "sql/violations.sql",
            {"delivery_id": candidate["delivery_id"], "example_limit": 10},
        ).fetchall()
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
        ]
        return {
            "checked_orders": checked,
            "failed_orders": failed,
            "failure_rate": failed / checked if checked and failed is not None else None,
            "failed_rules": [
                {"rule": check.qualityId, "measured_count": counts.get(check.qualityId)}
                for check in report.checks or []
                if check.result == "failed"
            ],
            "examples": examples,
            "diagnostics_available": True,
        }
    except Exception as error:
        logging.getLogger(__name__).warning(
            "Optional failure evidence unavailable for %s (%s)",
            candidate["delivery_id"],
            type(error).__name__,
        )
        return {
            "checked_orders": None,
            "failed_orders": None,
            "failure_rate": None,
            "failed_rules": [],
            "examples": [],
            "diagnostics_available": False,
        }
