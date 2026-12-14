import os
import subprocess
from pathlib import Path

import pytest

EXAMPLE = Path(__file__).resolve().parents[1]


def run_store_command(tmp_path, mode="store-delete", **overrides):
    kubectl = tmp_path / "kubectl"
    kubectl.write_text('#!/bin/sh\nprintf "%s\\n" "$*" >> "$KUBE_CALLS"\n')
    kubectl.chmod(0o755)
    calls = tmp_path / "calls"
    environment = os.environ.copy()
    environment.update(
        PATH=f"{tmp_path}:{environment['PATH']}",
        KUBE_CALLS=str(calls),
        KUBE_CONTEXT="kind-ukeire-test",
        STORE_NAMESPACE="ukeire",
        STORE_OPERATION_TIMEOUT="17s",
        AIRFLOW_NAMESPACE="data-engineering",
        SOURCE_DB_HOST="ukeire-store",
        SOURCE_DB_PORT="5432",
        SOURCE_DB_NAME="tpch_source",
        SOURCE_DB_SCHEMA="tpch_current",
        TARGET_DB_HOST="ukeire-store",
        TARGET_DB_PORT="5432",
        TARGET_DB_NAME="orders_target",
        TARGET_DB_OWNER_ROLE="contract_owner",
        CONFIRM_STORE_DELETE="kind-ukeire-test:ukeire",
    )
    environment.update(overrides)
    result = subprocess.run(
        ["bash", "scripts/store.sh", mode],
        cwd=EXAMPLE,
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )
    return result, calls.read_text().splitlines() if calls.exists() else []


def test_reset_deletes_only_named_resources_and_store_pvc(tmp_path):
    result, calls = run_store_command(tmp_path)
    assert result.returncode == 0, result.stderr
    assert all(call.startswith("--context kind-ukeire-test -n ukeire delete ") for call in calls)
    targets = {
        word: index for index, call in enumerate(calls) for word in call.split() if "/" in word
    }
    assert set(targets) == {
        "job/ukeire-init",
        "statefulset/ukeire-store",
        "pvc/data-ukeire-store-0",
        "service/ukeire-store",
        "configmap/ukeire-settings",
        "configmap/ukeire-source",
        "secret/ukeire-store-admin",
        "secret/ukeire-roles",
        "secret/ukeire-source-admin",
        "secret/ukeire-runtime",
        "secret/ukeire-validator",
        "rolebinding/ukeire-launcher",
        "role/ukeire-launcher",
    }
    assert (
        targets["job/ukeire-init"]
        < targets["statefulset/ukeire-store"]
        < targets["pvc/data-ukeire-store-0"]
    )
    assert "namespace" not in " ".join(calls)
    assert "--all" not in " ".join(calls)
    assert "--selector" not in " ".join(calls)


def test_reset_requires_confirmation(tmp_path):
    result, calls = run_store_command(tmp_path, CONFIRM_STORE_DELETE="")
    assert result.returncode != 0
    assert calls == []


def test_reset_scopes_confirmation_to_selected_store(tmp_path):
    result, calls = run_store_command(tmp_path, STORE_NAMESPACE="ukeire-preview")
    assert result.returncode != 0
    assert calls == []
    result, calls = run_store_command(
        tmp_path,
        STORE_NAMESPACE="ukeire-preview",
        CONFIRM_STORE_DELETE="kind-ukeire-test:ukeire-preview",
    )
    assert result.returncode == 0, result.stderr
    assert calls
    assert all(" -n ukeire-preview delete " in call for call in calls)


@pytest.mark.parametrize(
    ("mode", "override"),
    [
        ("store-up", {"TARGET_DB_HOST": "external-target"}),
        ("store-up", {"STORE_NAMESPACE": "other"}),
        ("store-up", {"STORE_NAMESPACE": "ukeire-demo", "AIRFLOW_NAMESPACE": "ukeire-demo"}),
        ("store-up", {"SOURCE_DB_NAME": "orders_target"}),
        ("store-init", {"SOURCE_DB_HOST": "external-source"}),
        ("store-init", {"TARGET_DB_HOST": "external-target"}),
        ("store-delete", {"SOURCE_DB_HOST": "external-source"}),
        ("store-delete", {"TARGET_DB_PORT": "15432"}),
    ],
)
def test_bundled_store_rejects_invalid_scope(tmp_path, mode, override):
    result, calls = run_store_command(tmp_path, mode, **override)
    assert result.returncode != 0
    assert calls == []


def test_store_up_requires_shared_administrator(tmp_path):
    result, calls = run_store_command(
        tmp_path,
        mode="store-up",
        STORE_ADMIN_USER="postgres",
        STORE_ADMIN_PASSWORD="local-admin",
        SOURCE_ADMIN_USER="postgres",
        SOURCE_ADMIN_PASSWORD="different-admin",
        SOURCE_DB_PASSWORD="local-source",
        TARGET_PUBLISHER_PASSWORD="local-target",
        TARGET_READER_PASSWORD="local-reader",
        TARGET_VALIDATOR_PASSWORD="local-validator",
    )
    assert result.returncode != 0
    assert "Shared PostgreSQL instance requires one administrator login" in result.stderr
    assert calls == []


@pytest.mark.parametrize(
    ("collision", "message"),
    [
        ({"TARGET_DB_OWNER_ROLE": "publisher"}, "owner and publisher share username"),
        ({"TARGET_READER_USER": "publisher"}, "publisher and reader share username"),
        ({"TARGET_PUBLISHER_PASSWORD": "admin"}, "administrator and publisher share password"),
        ({"SOURCE_DB_PASSWORD": "admin"}, "administrator and source_reader share password"),
    ],
)
def test_store_up_rejects_shared_role_credentials(tmp_path, collision, message):
    credentials = {
        "STORE_ADMIN_USER": "postgres",
        "STORE_ADMIN_PASSWORD": "admin",
        "SOURCE_ADMIN_USER": "postgres",
        "SOURCE_ADMIN_PASSWORD": "admin",
        "SOURCE_DB_USER": "source_reader",
        "SOURCE_DB_PASSWORD": "source",
        "TARGET_PUBLISHER_USER": "publisher",
        "TARGET_PUBLISHER_PASSWORD": "publisher",
        "TARGET_READER_USER": "reader",
        "TARGET_READER_PASSWORD": "reader",
        "TARGET_VALIDATOR_USER": "validator",
        "TARGET_VALIDATOR_PASSWORD": "validator",
    }
    result, calls = run_store_command(tmp_path, "store-up", **(credentials | collision))
    assert result.returncode != 0
    assert message in result.stderr
    assert calls == []
