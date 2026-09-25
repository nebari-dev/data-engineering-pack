import argparse
import json
import os

from contract_delivery.delivery import (
    DeliveryRequest,
    prepare_candidate,
    publish_candidate,
    validate_candidate,
)
from contract_delivery.store import (
    connect_source_admin,
    connect_store_admin,
    connect_target,
    execute,
    initialize,
)
from contract_delivery.validation import load_active_contract


def main():
    parser = argparse.ArgumentParser()
    subcommands = parser.add_subparsers(dest="command", required=True)
    subcommands.add_parser("init")
    subcommands.add_parser("check-contract")
    for command in ("prepare", "validate", "publish"):
        run = subcommands.add_parser(command)
        run.add_argument(
            "request",
            help='JSON object, for example {"reporting_month":"1995-09",'
            '"candidate_revision":0,"expected_revision":null}',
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
    result = {
        "prepare": prepare_candidate,
        "validate": validate_candidate,
        "publish": publish_candidate,
    }[args.command](request)
    summary = {
        "delivery_id": str(result["delivery_id"]),
        "reporting_month": result["reporting_month"].strftime("%Y-%m"),
        "candidate_revision": result["candidate_revision"],
        "status": result["status"],
        "validator_run_id": (result["report"] or {}).get("runId"),
    }
    if result["status"] == "held":
        summary["evidence"] = result["evidence"]
    print(json.dumps(summary))
    expected_status = {
        "prepare": None,
        "validate": ("validated", "published"),
        "publish": ("published",),
    }[args.command]
    return 0 if expected_status is None or result["status"] in expected_status else 1


if __name__ == "__main__":
    raise SystemExit(main())
