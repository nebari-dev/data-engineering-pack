import argparse
import json
import logging
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

from openlineage.client.event_v2 import RunState

from contract_delivery.delivery import (
    prepare_delivery,
    publish_delivery,
    validate_delivery,
)
from contract_delivery.lineage import LineageRun
from contract_delivery.models import DeliveryRequest, DeliveryRow
from contract_delivery.store import provision
from contract_delivery.validation import load_contract

HELD_EXIT_CODE = 3
TERMINATION_MESSAGE_PATH = Path("/dev/termination-log")


def _try_lineage[ResultT](
    action: Callable[..., ResultT], *args: Any, **kwargs: Any
) -> ResultT | None:
    try:
        return action(*args, **kwargs)
    except Exception:
        logging.getLogger(__name__).exception("OpenLineage event unavailable")
        return None


def main() -> int:
    logging.basicConfig(
        level=logging.INFO,
        stream=sys.stderr,
        format="%(levelname)s %(name)s: %(message)s",
    )
    parser = argparse.ArgumentParser()
    subcommands = parser.add_subparsers(dest="command", required=True)
    subcommands.add_parser("init")
    subcommands.add_parser("check-contract")
    for command in ("prepare", "validate", "publish"):
        run = subcommands.add_parser(command)
        run.add_argument(
            "request",
            help="JSON request with reporting_month, airflow_instance_id, and request_key",
        )
    args = parser.parse_args()
    if args.command == "check-contract":
        load_contract()
        return 0
    if args.command == "init":
        provision()
        return 0
    request = DeliveryRequest.model_validate_json(args.request)
    lineage = _try_lineage(LineageRun, args.command, request)
    if lineage:
        _try_lineage(lineage.start)
    effects: dict[str, bool] = {}
    result: DeliveryRow
    try:
        if args.command == "prepare":
            prepared = prepare_delivery(request)
            result = prepared
            effects = {
                "delivery_created": prepared["delivery_created"],
                "source_read": prepared["source_read"],
            }
        elif args.command == "publish":
            published = publish_delivery(request)
            result = published
            effects = {"publication_changed": published["publication_changed"]}
        else:
            result = validate_delivery(request)
    except Exception:
        if lineage:
            _try_lineage(lineage.finish, RunState.FAIL)
        raise
    summary = {
        "delivery_id": str(result["delivery_id"]),
        "reporting_month": result["reporting_month"].strftime("%Y-%m"),
        "observation_sequence": result["observation_sequence"],
        "registered_at": result["registered_at"].isoformat(),
        "status": result["status"],
        "validator_run_id": (result["report"] or {}).get("runId"),
    }
    summary.update(effects)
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
            effects,
        )
    if not accepted and result["status"] == "held":
        message = (
            f"Contract held for {summary['reporting_month']}. "
            f"Delivery {summary['delivery_id']}. Publication unchanged. See task logs for evidence."
        )
        print(message, file=sys.stderr)
        if TERMINATION_MESSAGE_PATH.exists():
            try:
                TERMINATION_MESSAGE_PATH.write_text(message + "\n", encoding="utf-8")
            except OSError:
                logging.getLogger(__name__).warning("Cannot write Kubernetes termination message")
        return HELD_EXIT_CODE
    return 0 if accepted else 1


if __name__ == "__main__":
    raise SystemExit(main())
