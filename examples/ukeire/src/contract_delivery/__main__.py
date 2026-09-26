import argparse
import json
import logging
import os

from openlineage.client.event_v2 import RunState

from contract_delivery.delivery import (
    prepare_candidate,
    publish_candidate,
    validate_candidate,
)
from contract_delivery.lineage import LineageRun
from contract_delivery.models import DeliveryRequest
from contract_delivery.store import (
    connect_source_admin,
    connect_store_admin,
    connect_target,
    execute,
    initialize,
)
from contract_delivery.tpch_snapshots import snapshot_for_revision
from contract_delivery.validation import load_active_contract


def _try_lineage(action, *args, **kwargs):
    try:
        return action(*args, **kwargs)
    except Exception:
        logging.getLogger(__name__).exception("OpenLineage event unavailable")
        return None


def main():
    parser = argparse.ArgumentParser()
    subcommands = parser.add_subparsers(dest="command", required=True)
    subcommands.add_parser("init")
    subcommands.add_parser("check-contract")
    for command in ("prepare", "validate", "publish"):
        run = subcommands.add_parser(command)
        run.add_argument(
            "request",
            help='JSON object, for example {"reporting_month":"1995-09","candidate_revision":0}',
        )
    args = parser.parse_args()
    if args.command == "check-contract":
        load_active_contract()
        return 0
    if args.command == "init":
        with connect_store_admin() as connection:
            execute(
                connection,
                "sql/target_roles.sql",
                {
                    "target_password": os.environ["TARGET_DB_PASSWORD"],
                    "target_reader_password": os.environ["TARGET_DB_READER_PASSWORD"],
                    "target_validator_password": os.environ["TARGET_VALIDATOR_PASSWORD"],
                },
                target_user=os.environ["TARGET_DB_USER"],
                target_reader=os.environ["TARGET_DB_READER_USER"],
                target_validator=os.environ["TARGET_VALIDATOR_USER"],
            )
            execute(
                connection,
                "sql/target_ownership.sql",
                target_database=os.environ["TARGET_DB_NAME"],
                target_user=os.environ["TARGET_DB_USER"],
            )
        with connect_target() as connection:
            execute(connection, "sql/tpch_functions.sql")
            initialize(connection)
        with connect_source_admin() as connection:
            execute(
                connection,
                "sql/source_role.sql",
                {"source_password": os.environ["SOURCE_DB_PASSWORD"]},
                source_user=os.environ["SOURCE_DB_USER"],
            )
            execute(
                connection,
                "sql/source_access.sql",
                source_database=os.environ["SOURCE_DB_NAME"],
                source_user=os.environ["SOURCE_DB_USER"],
            )
        return 0
    request = DeliveryRequest.model_validate_json(args.request)
    lineage = _try_lineage(LineageRun, args.command, request)
    if lineage:
        _try_lineage(lineage.start)
    snapshot = None
    try:
        if args.command == "prepare":
            snapshot = snapshot_for_revision(request.candidate_revision)
            result = prepare_candidate(request, snapshot)
        else:
            result = {
                "validate": validate_candidate,
                "publish": publish_candidate,
            }[args.command](request)
    except Exception:
        if lineage:
            _try_lineage(lineage.finish, RunState.FAIL)
        raise
    summary = {
        "delivery_id": str(result["delivery_id"]),
        "reporting_month": result["reporting_month"].strftime("%Y-%m"),
        "candidate_revision": result["candidate_revision"],
        "snapshot_name": result["snapshot_name"],
        "source_snapshot_at": result["source_snapshot_at"].isoformat(),
        "status": result["status"],
        "validator_run_id": (result["report"] or {}).get("runId"),
    }
    if result["status"] == "held":
        summary["evidence"] = result["evidence"]
    print(json.dumps(summary))
    expected_status = {
        "prepare": None,
        "validate": ("validated", "published", "stale"),
        "publish": ("published", "stale"),
    }[args.command]
    accepted = expected_status is None or result["status"] in expected_status
    if lineage:
        _try_lineage(
            lineage.finish,
            RunState.COMPLETE if accepted else RunState.FAIL,
            result,
            snapshot=snapshot,
        )
    return 0 if accepted else 1


if __name__ == "__main__":
    raise SystemExit(main())
