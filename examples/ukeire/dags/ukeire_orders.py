import hashlib
import os
import subprocess
import sys
from datetime import timedelta
from pathlib import Path
from tempfile import gettempdir

from airflow.providers.standard.operators.python import PythonOperator
from airflow.sdk import DAG, Connection, Param

REQUEST_TEMPLATE = (
    "{{ {"
    "'reporting_month': params.reporting_month, "
    "'airflow_instance_id': var.value.ukeire_airflow_instance_id, "
    "'request_key': [dag.dag_id, run_id] | tojson"
    "} | tojson }}"
)
PARENT_TEMPLATE = (
    "{{ macros.OpenLineageProviderPlugin.lineage_parent_id(task_instance) "
    "if macros.OpenLineageProviderPlugin is defined else '' }}"
)


def database_env(connection: Connection, prefix: str, credentials: str) -> dict[str, str]:
    if not all((connection.host, connection.schema, connection.login, connection.password)):
        raise ValueError(f"{connection.conn_id} requires host, database, login and password")
    schema = connection.extra_dejson.get("schema")
    if not isinstance(schema, str) or not schema.strip():
        raise ValueError(f"{connection.conn_id} requires PostgreSQL schema in Extra")
    return {
        f"{prefix}_DB_HOST": connection.host,
        f"{prefix}_DB_PORT": str(connection.port or 5432),
        f"{prefix}_DB_NAME": connection.schema,
        f"{credentials}_USER": connection.login,
        f"{credentials}_PASSWORD": connection.password,
        f"{prefix}_DB_SCHEMA": schema,
    }


def run_delivery(command: str, request: str, parent: str) -> None:
    root = Path(__file__).resolve().parents[1]
    lock_digest = hashlib.sha256((root / "uv.lock").read_bytes()).hexdigest()
    venv = Path(gettempdir()) / f"ukeire-venv-{lock_digest}"
    env = {
        key: os.environ[key]
        for key in ("PATH", "HOME", "SSL_CERT_FILE", "REQUESTS_CA_BUNDLE", "UV_DEFAULT_INDEX")
        if key in os.environ
    }
    subprocess.run(
        ["sh", "scripts/sync-runtime.sh", sys.executable],
        cwd=root,
        env=env | {"UV_PROJECT_ENVIRONMENT": str(venv)},
        check=True,
    )

    role = "validator" if command == "validate" else "publisher"
    target = Connection.get(f"ukeire_{role}")
    target_settings = target.extra_dejson
    env.update(database_env(target, "TARGET", f"TARGET_{role.upper()}"))
    env.update(
        PYTHONPATH=str(root / "src"),
        PGCONNECT_TIMEOUT=str(target_settings.get("connect_timeout", 10)),
        PGOPTIONS=target_settings.get("options", "-c statement_timeout=30000 -c lock_timeout=5000"),
    )
    if command == "prepare":
        env.update(database_env(Connection.get("ukeire_source"), "SOURCE", "SOURCE_DB"))
    elif command == "validate":
        reader = Connection.get("ukeire_reader")
        if (reader.host, reader.port or 5432, reader.schema) != (
            target.host,
            target.port or 5432,
            target.schema,
        ):
            raise ValueError("ukeire_reader and ukeire_validator must use the same database")
        if not reader.login or not reader.password:
            raise ValueError("ukeire_reader requires login and password")
        if reader.login == target.login:
            raise ValueError("ukeire_reader and ukeire_validator require separate logins")
        env.update(
            DATACONTRACT_POSTGRES_USERNAME=reader.login,
            DATACONTRACT_POSTGRES_PASSWORD=reader.password,
        )

    if parent:
        from airflow.providers.openlineage import conf as lineage_conf

        transport = lineage_conf.transport()
        if transport.get("type") != "http":
            raise ValueError("Ukeire requires Airflow OpenLineage HTTP transport")
        env.update(OPENLINEAGE_PARENT_ID=parent, OPENLINEAGE_URL=transport["url"])
        if endpoint := transport.get("endpoint"):
            env["OPENLINEAGE_ENDPOINT"] = endpoint
        if api_key := (transport.get("auth") or {}).get("apiKey"):
            env["OPENLINEAGE_API_KEY"] = api_key

    subprocess.run(
        [str(venv / "bin/python"), "-m", "contract_delivery", command, request],
        cwd=root,
        env=env,
        check=True,
    )


with DAG(
    "ukeire_orders",
    schedule=None,
    catchup=False,
    max_active_runs=1,
    default_args={
        "retry_delay": timedelta(seconds=30),
        "execution_timeout": timedelta(minutes=5),
    },
    params={
        "reporting_month": Param("1995-09", type="string", pattern="^[0-9]{4}-(0[1-9]|1[0-2])$"),
    },
):

    def delivery_task(command: str, *, retries: int = 1) -> PythonOperator:
        return PythonOperator(
            task_id=f"{command}_delivery",
            python_callable=run_delivery,
            op_args=[command, REQUEST_TEMPLATE, PARENT_TEMPLATE],
            retries=retries,
        )

    prepare = delivery_task("prepare")
    validate = delivery_task("validate", retries=0)
    publish = delivery_task("publish")
    prepare >> validate >> publish
