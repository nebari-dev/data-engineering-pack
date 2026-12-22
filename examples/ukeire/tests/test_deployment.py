import ast
import json
import os
import subprocess
from base64 import b64encode
from pathlib import Path
from uuid import uuid4

import pytest
import yaml
from jinja2 import Environment, StrictUndefined

from contract_delivery.models import DeliveryRequest

EXAMPLE = Path(__file__).resolve().parents[1]


def dag_template(name):
    tree = ast.parse((EXAMPLE / "dags/ukeire_orders.py").read_text())
    template = next(
        ast.literal_eval(node.value)
        for node in tree.body
        if isinstance(node, ast.Assign)
        and any(isinstance(target, ast.Name) and target.id == name for target in node.targets)
    )
    return Environment(undefined=StrictUndefined).from_string(template)


def test_lineage_parent_is_optional():
    template = dag_template("PARENT_TEMPLATE")
    assert template.render(macros={}) == ""
    macros = {"OpenLineageProviderPlugin": {"lineage_parent_id": lambda task: f"parent/{task}"}}
    assert template.render(macros=macros, task_instance="task") == "parent/task"


def test_request_template_renders_trusted_request():
    rendered = dag_template("REQUEST_TEMPLATE").render(
        params={
            "reporting_month": "1995-09",
            "airflow_instance_id": "injected",
            "request_key": "injected",
        },
        var={"value": {"ukeire_airflow_instance_id": "2aa2e12b-8194-4d32-9fe5-bbf1ba6e3ef9"}},
        dag={"dag_id": "ukeire_orders"},
        run_id="manual__2026-09-26T18:50:15.231399+00:00",
    )
    request = DeliveryRequest.model_validate_json(rendered)
    assert request.reporting_month == "1995-09"
    assert str(request.instance_id) == "2aa2e12b-8194-4d32-9fe5-bbf1ba6e3ef9"
    assert json.loads(request.request_key) == [
        "ukeire_orders",
        "manual__2026-09-26T18:50:15.231399+00:00",
    ]


@pytest.mark.parametrize("target", ["airflow", "dagster"])
def test_runtime_secret_requires_explicit_namespace(tmp_path, target):
    kubectl = tmp_path / "kubectl"
    kubectl.write_text('#!/bin/sh\ntouch "$0.called"\nexit 1\n')
    kubectl.chmod(0o755)
    result = subprocess.run(
        ["make", "-s", f"{target}-secret", "ENV_FILE=example.env"],
        cwd=EXAMPLE,
        env={
            "PATH": f"{tmp_path}:{os.environ['PATH']}",
            "KUBE_CONTEXT": "test",
            "UKEIRE_INSTANCE_ID": str(uuid4()),
        },
        capture_output=True,
        text=True,
    )
    assert result.returncode != 0
    assert f"{target.upper()}_NAMESPACE" in result.stderr
    assert not (tmp_path / "kubectl.called").exists()


def render_runtime_secret(tmp_path, target):
    kubectl = tmp_path / "kubectl"
    kubectl.write_text("""#!/bin/sh
case "$*" in
    *"-n ukeire-test get configmap/ukeire-settings secret/ukeire-roles "*) echo "$FIXTURE" ;;
    *"-n airflow-test get secret ukeire-airflow "*) ;;
    *"-n airflow-test create secret generic ukeire-airflow --from-env-file=/dev/stdin") cat ;;
    *"-n dagster-test get secret ukeire-runtime "*) ;;
    *"-n dagster-test create secret generic ukeire-runtime --from-env-file=/dev/stdin") cat ;;
    *) exit 1 ;;
esac
""")
    kubectl.chmod(0o755)
    settings = {
        "PGCONNECT_TIMEOUT": "12",
        "PGOPTIONS": "-c lock_timeout=3000",
        "TARGET_DB_OWNER_ROLE": "excluded",
    }
    for db in ("SOURCE_DB", "TARGET_DB"):
        settings[f"{db}_HOST"] = "source" if db == "SOURCE_DB" else "target"
        settings[f"{db}_PORT"] = "5433" if db == "SOURCE_DB" else "5434"
        settings[f"{db}_NAME"] = db
        settings[f"{db}_SCHEMA"] = db + "_schema"
    roles = {}
    for prefix in ("SOURCE_DB", "TARGET_PUBLISHER", "TARGET_VALIDATOR", "TARGET_READER"):
        roles[f"{prefix}_USER"] = b64encode(prefix.encode()).decode()
        roles[f"{prefix}_PASSWORD"] = b64encode(f'{prefix}=":#'.encode()).decode()
    items = [
        {"metadata": {"name": "ukeire-settings"}, "data": settings},
        {"metadata": {"name": "ukeire-roles"}, "data": roles},
    ]
    instance_id = "2AA2E12B-8194-4D32-9FE5-BBF1BA6E3EF9"
    result = subprocess.run(
        ["make", "--no-print-directory", "-s", f"{target}-secret", "ENV_FILE=example.env"],
        cwd=EXAMPLE,
        env={
            "PATH": f"{tmp_path}:{os.environ['PATH']}",
            "FIXTURE": json.dumps({"items": items}),
            "KUBE_CONTEXT": "test",
            "STORE_NAMESPACE": "ukeire-test",
            "AIRFLOW_NAMESPACE": "airflow-test",
            "DAGSTER_NAMESPACE": "dagster-test",
            "UKEIRE_INSTANCE_ID": instance_id,
            "TARGET_DB_OWNER_ROLE": "invalid-role",
            "SOURCE_DB_NAME": "stale",
            "TARGET_DB_NAME": "stale",
            "STORE_ADMIN_PASSWORD": "excluded",
            "TARGET_PUBLISHER_PASSWORD": "excluded",
        },
        capture_output=True,
        text=True,
        check=True,
    )
    assert "excluded" not in result.stdout
    return dict(line.split("=", 1) for line in result.stdout.splitlines()), instance_id, settings


def test_airflow_secret_uses_only_store_runtime_logins(tmp_path):
    env, instance_id, settings = render_runtime_secret(tmp_path, "airflow")
    assert env.pop("AIRFLOW_VAR_UKEIRE_AIRFLOW_INSTANCE_ID") == instance_id.lower()
    assert len(env) == 4
    for role in ("SOURCE", "PUBLISHER", "VALIDATOR", "READER"):
        conn = json.loads(env[f"AIRFLOW_CONN_UKEIRE_{role}"])
        db = "SOURCE_DB" if role == "SOURCE" else "TARGET_DB"
        assert conn["host"] == settings[f"{db}_HOST"] + ".ukeire-test.svc"
        assert conn["port"] == int(settings[f"{db}_PORT"])
        assert conn["login"] == ("SOURCE_DB" if role == "SOURCE" else f"TARGET_{role}")
        assert conn["password"] == f'{conn["login"]}=":#'
        assert conn["schema"] == db
        if role != "READER":
            assert conn["extra"]["schema"] == conn["schema"] + "_schema"
        if role in ("PUBLISHER", "VALIDATOR"):
            assert conn["extra"]["connect_timeout"] == 12
            assert conn["extra"]["options"] == settings["PGOPTIONS"]


def test_dagster_secret_uses_only_store_runtime_logins(tmp_path):
    env, instance_id, settings = render_runtime_secret(tmp_path, "dagster")
    assert env.pop("UKEIRE_INSTANCE_ID") == instance_id
    for prefix in ("SOURCE_DB", "TARGET_PUBLISHER", "TARGET_VALIDATOR"):
        assert env.pop(f"{prefix}_USER") == prefix
        assert env.pop(f"{prefix}_PASSWORD") == f'{prefix}=":#'
    assert env.pop("DATACONTRACT_POSTGRES_USERNAME") == "TARGET_READER"
    assert env.pop("DATACONTRACT_POSTGRES_PASSWORD") == 'TARGET_READER=":#'
    del settings["TARGET_DB_OWNER_ROLE"]
    assert env == settings | {
        "SOURCE_DB_HOST": "source.ukeire-test.svc",
        "TARGET_DB_HOST": "target.ukeire-test.svc",
    }


@pytest.mark.parametrize(
    "override",
    [
        {"SOURCE_DB_HOST": "external-source"},
        {"TARGET_DB_HOST": "external-target"},
        {"PGHOST": "external-target"},
        {"PGPORT": "15432"},
        {"SOURCE_DB_NAME": "orders_target"},
    ],
)
def test_initialization_rejects_external_or_shared_database_before_creation(tmp_path, override):
    manifest = yaml.safe_load((EXAMPLE / "deploy/init-job.yaml").read_text())
    source = next(
        container
        for container in manifest["spec"]["template"]["spec"]["initContainers"]
        if container["name"] == "source"
    )
    calls = tmp_path / "calls"
    for name in ("createdb", "psql"):
        executable = tmp_path / name
        executable.write_text('#!/bin/sh\nprintf "%s\\n" "$0" >> "$COMMAND_CALLS"\n')
        executable.chmod(0o755)
    environment = os.environ.copy()
    environment.update(
        PATH=f"{tmp_path}:{environment['PATH']}",
        COMMAND_CALLS=str(calls),
        SOURCE_DB_HOST="ukeire-store",
        SOURCE_DB_PORT="5432",
        SOURCE_DB_NAME="tpch_source",
        SOURCE_DB_SCHEMA="tpch_current",
        TARGET_DB_HOST="ukeire-store",
        TARGET_DB_PORT="5432",
        TARGET_DB_NAME="orders_target",
        PGHOST="ukeire-store",
        PGPORT="5432",
    )
    environment.update(override)
    result = subprocess.run(
        source["command"],
        cwd=EXAMPLE,
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
    assert not calls.exists()
