import ast
import copy
import hashlib
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest
import yaml
from jinja2 import Environment, StrictUndefined

from contract_delivery.models import DeliveryRequest

EXAMPLE = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "ukeire_dag_check", EXAMPLE / "scripts/check_airflow_dag.py"
)
checker = importlib.util.module_from_spec(spec)
spec.loader.exec_module(checker)


def test_request_template_renders_trusted_request():
    tree = ast.parse((EXAMPLE / "dags/ukeire_orders.py").read_text())
    template = next(
        ast.literal_eval(node.value)
        for node in tree.body
        if isinstance(node, ast.Assign)
        and any(
            isinstance(target, ast.Name) and target.id == "REQUEST_TEMPLATE"
            for target in node.targets
        )
    )
    rendered = (
        Environment(undefined=StrictUndefined)
        .from_string(template)
        .render(
            params={
                "reporting_month": "1995-09",
                "airflow_instance_id": "injected",
                "request_key": "injected",
            },
            var={"value": {"ukeire_airflow_instance_id": "2aa2e12b-8194-4d32-9fe5-bbf1ba6e3ef9"}},
            dag={"dag_id": "ukeire_orders"},
            run_id="manual__2026-09-26T18:50:15.231399+00:00",
        )
    )
    request = DeliveryRequest.model_validate_json(rendered)
    assert request.reporting_month == "1995-09"
    assert str(request.airflow_instance_id) == "2aa2e12b-8194-4d32-9fe5-bbf1ba6e3ef9"
    assert json.loads(request.request_key) == [
        "ukeire_orders",
        "manual__2026-09-26T18:50:15.231399+00:00",
    ]


class Params(dict):
    def get_param(self, name):
        return self[name]


def example_dag():
    def task(task_id, downstream, secret, retries):
        return SimpleNamespace(
            task_id=task_id,
            downstream_task_ids=set(downstream),
            image="ukeire:local-01",
            namespace="ukeire",
            retries=retries,
            arguments=[task_id, "{{ {'reporting_month': params.reporting_month} | tojson }}"],
            env_from=[
                SimpleNamespace(config_map_ref=SimpleNamespace(name="ukeire-settings")),
                SimpleNamespace(secret_ref=SimpleNamespace(name=secret)),
            ],
        )

    return SimpleNamespace(
        dag_id="ukeire_orders",
        params=Params(
            reporting_month=SimpleNamespace(value="1995-09", schema={"type": "string"}),
        ),
        tasks=[
            task("prepare_delivery", ["validate_delivery"], "ukeire-runtime", 1),
            task("validate_delivery", ["publish_delivery"], "ukeire-validator", 0),
            task("publish_delivery", [], "ukeire-runtime", 1),
        ],
    )


def test_dag_comparison_detects_execution_changes():
    expected = example_dag()
    actual = copy.deepcopy(expected)
    actual.tasks[0].env_from = [
        {"config_map_ref": {"name": "ukeire-settings"}},
        {"secret_ref": {"name": "ukeire-runtime"}},
    ]
    assert checker.differences(expected, actual) == []
    actual.tasks[0].env_from = repr(actual.tasks[0].env_from)
    assert checker.differences(expected, actual) == []

    actual.tasks[0].image = "ukeire:old"
    actual.tasks[1].arguments = ["old"]
    actual.tasks[1].retries = 1
    actual.tasks[2].env_from[1].secret_ref.name = "wrong-secret"
    actual.params.get_param("reporting_month").schema["pattern"] = "wrong"
    assert checker.differences(expected, actual) == [
        "params.reporting_month.schema",
        "tasks.prepare_delivery.image",
        "tasks.publish_delivery.secrets",
        "tasks.validate_delivery.arguments",
        "tasks.validate_delivery.retries",
    ]


def test_dag_mount_rejects_stale_files(tmp_path):
    (tmp_path / "ukeire_orders.py").write_text("version one")
    (tmp_path / "image").write_text("ukeire:local-01")
    (tmp_path / "namespace").write_text("ukeire")
    checksum = hashlib.sha256(b"version one").hexdigest()
    assert checker.mount_problem(tmp_path, checksum, "ukeire:local-01", "ukeire") is None
    (tmp_path / "ukeire_orders.py").write_text("version two")
    assert checker.mount_problem(tmp_path, checksum, "ukeire:local-01", "ukeire") == (
        "mounted DAG file checksum"
    )


def test_worker_verification_does_not_read_serialized_dag(tmp_path, monkeypatch):
    (tmp_path / "ukeire_orders.py").write_text("version one")
    (tmp_path / "image").write_text("ukeire:local-01")
    (tmp_path / "namespace").write_text("ukeire")
    checksum = hashlib.sha256(b"version one").hexdigest()
    airflow = ModuleType("airflow")
    airflow.__path__ = []
    processing = ModuleType("airflow.dag_processing")
    processing.__path__ = []
    dagbag = ModuleType("airflow.dag_processing.dagbag")
    dagbag.DagBag = lambda **_: SimpleNamespace(
        dags={"ukeire_orders": example_dag()}, import_errors={}
    )
    for name, module in (
        ("airflow", airflow),
        ("airflow.dag_processing", processing),
        ("airflow.dag_processing.dagbag", dagbag),
    ):
        monkeypatch.setitem(sys.modules, name, module)

    assert (
        checker.main(
            [
                str(tmp_path),
                checksum,
                "ukeire:local-01",
                "ukeire",
                "worker",
                "1",
            ]
        )
        == 0
    )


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
    for name in ("createdb", "pg_restore", "psql"):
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
