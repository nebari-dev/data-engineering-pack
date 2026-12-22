"""Format bundled store settings for kubectl create secret --from-env-file."""

import json
import os
import sys
from base64 import b64decode
from uuid import UUID

resources = {item["metadata"]["name"]: item["data"] for item in json.load(sys.stdin)["items"]}
settings = resources["ukeire-settings"]
roles = resources["ukeire-roles"]
namespace = os.environ["STORE_NAMESPACE"]
try:
    instance_id = UUID(os.environ["UKEIRE_INSTANCE_ID"])
except ValueError:
    sys.exit("UKEIRE_INSTANCE_ID must be a UUID")


def credential(key):
    if not roles.get(key):
        raise SystemExit(f"Missing store credential {key}")
    return b64decode(roles[key], validate=True).decode()


def connection(role):
    db = "SOURCE_DB" if role == "SOURCE" else "TARGET_DB"
    prefix = "SOURCE_DB" if role == "SOURCE" else f"TARGET_{role}"
    service = settings[f"{db}_HOST"]
    value = {
        "conn_type": "postgres",
        "host": f"{service}.{namespace}.svc",
        "port": int(settings[f"{db}_PORT"]),
        "schema": settings[f"{db}_NAME"],
        "login": credential(f"{prefix}_USER"),
        "password": credential(f"{prefix}_PASSWORD"),
    }
    if role != "READER":
        value["extra"] = {"schema": settings[f"{db}_SCHEMA"]}
    if role in ("PUBLISHER", "VALIDATOR"):
        value["extra"].update(
            connect_timeout=int(settings["PGCONNECT_TIMEOUT"]), options=settings["PGOPTIONS"]
        )
    return json.dumps(value)


for role in ("SOURCE", "PUBLISHER", "VALIDATOR", "READER"):
    print(f"AIRFLOW_CONN_UKEIRE_{role}={connection(role)}")
print(f"AIRFLOW_VAR_UKEIRE_AIRFLOW_INSTANCE_ID={instance_id}")
