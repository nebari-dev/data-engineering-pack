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
raw_instance_id = os.environ["UKEIRE_INSTANCE_ID"]
try:
    instance_id = UUID(raw_instance_id)
except ValueError:
    sys.exit("UKEIRE_INSTANCE_ID must be a UUID")


def credential(key):
    if not roles.get(key):
        raise SystemExit(f"Missing store credential {key}")
    return b64decode(roles[key], validate=True).decode()


def host(db):
    service = settings[f"{db}_HOST"]
    return f"{service}.{namespace}.svc"


def airflow_connection(role):
    db = "SOURCE_DB" if role == "SOURCE" else "TARGET_DB"
    prefix = "SOURCE_DB" if role == "SOURCE" else f"TARGET_{role}"
    value = {
        "conn_type": "postgres",
        "host": host(db),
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


def dagster_env():
    env = {
        "UKEIRE_INSTANCE_ID": raw_instance_id,
        "PGCONNECT_TIMEOUT": settings["PGCONNECT_TIMEOUT"],
        "PGOPTIONS": settings["PGOPTIONS"],
        "DATACONTRACT_POSTGRES_USERNAME": credential("TARGET_READER_USER"),
        "DATACONTRACT_POSTGRES_PASSWORD": credential("TARGET_READER_PASSWORD"),
    }
    for db in ("SOURCE_DB", "TARGET_DB"):
        env[f"{db}_HOST"] = host(db)
        for key in (f"{db}_PORT", f"{db}_NAME", f"{db}_SCHEMA"):
            env[key] = settings[key]
    for prefix in ("SOURCE_DB", "TARGET_PUBLISHER", "TARGET_VALIDATOR"):
        for key in (f"{prefix}_USER", f"{prefix}_PASSWORD"):
            env[key] = credential(key)
    return env


if sys.argv[1] == "airflow-secret":
    for role in ("SOURCE", "PUBLISHER", "VALIDATOR", "READER"):
        print(f"AIRFLOW_CONN_UKEIRE_{role}={airflow_connection(role)}")
    print(f"AIRFLOW_VAR_UKEIRE_AIRFLOW_INSTANCE_ID={instance_id}")
elif sys.argv[1] == "dagster-secret":
    for key, value in dagster_env().items():
        if any(char in value for char in "\r\n\0"):
            sys.exit(f"Invalid value for {key} in kubectl env file")
        print(f"{key}={value}")
else:
    sys.exit("Expected airflow-secret or dagster-secret")
