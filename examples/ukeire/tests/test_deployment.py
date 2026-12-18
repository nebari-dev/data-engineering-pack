import ast
import json
import os
import subprocess
from pathlib import Path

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
    assert str(request.airflow_instance_id) == "2aa2e12b-8194-4d32-9fe5-bbf1ba6e3ef9"
    assert json.loads(request.request_key) == [
        "ukeire_orders",
        "manual__2026-09-26T18:50:15.231399+00:00",
    ]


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
