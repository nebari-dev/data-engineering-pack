import argparse
import subprocess
from pathlib import Path

import yaml

CHART = Path(__file__).resolve().parents[1] / "addons" / "dagster"
NAMESPACE = "pack-ci"
HELM_ARGS = [
    "--skip-schema-validation",  # Upstream values schema references external schemas.
    "--namespace",
    NAMESPACE,
    "--set-string",
    "nebariapp.hostname=dagster.example.test",
]


def render(release, *overrides, check=True):
    print(f"Rendering Dagster release {release}", flush=True)
    return subprocess.run(
        ["helm", "template", release, str(CHART), *HELM_ARGS, *overrides],
        check=check,
        text=True,
        stdout=subprocess.PIPE,
        stderr=None if check else subprocess.PIPE,
    )


def check_render(release, *overrides, secret="dagster-db", port=80, external_host=None):
    documents = [
        doc for doc in yaml.safe_load_all(render(release, *overrides).stdout) if doc
    ]
    (app,) = (doc for doc in documents if doc["kind"] == "NebariApp")
    assert app["metadata"]["name"] == release, app["metadata"]
    assert app["metadata"]["namespace"] == NAMESPACE, app["metadata"]

    (service,) = (
        doc
        for doc in documents
        if doc["kind"] == "Service"
        and doc["metadata"].get("labels", {}).get("component") == "dagster-webserver"
    )
    assert port in {entry["port"] for entry in service["spec"]["ports"]}, service[
        "spec"
    ]
    assert app["spec"]["service"] == {
        "name": service["metadata"]["name"],
        "port": port,
    }, f"{release}: NebariApp must route to rendered webserver Service on port {port}"

    database = [doc for doc in documents if doc["kind"] == "StatefulSet"]
    expected_ref = {"name": secret, "key": "postgresql-password"}
    for component in ("dagster-webserver", "dagster-daemon"):
        (deployment,) = (
            doc
            for doc in documents
            if doc["kind"] == "Deployment"
            and doc["metadata"]["labels"].get("component") == component
        )
        check_secret(deployment, "DAGSTER_PG_PASSWORD", expected_ref)

    if external_host is None:
        (postgres,) = database
        check_secret(postgres, "POSTGRES_PASSWORD", expected_ref)
    else:
        assert not database, f"{release}: external PostgreSQL rendered a StatefulSet"
        (settings,) = (
            yaml.safe_load(doc["data"]["dagster.yaml"])
            for doc in documents
            if doc["kind"] == "ConfigMap" and "dagster.yaml" in doc.get("data", {})
        )
        for storage in ("run_storage", "event_log_storage", "schedule_storage"):
            host = settings[storage]["config"]["postgres_db"]["hostname"]
            assert host == external_host, f"{release}: {storage} points to {host!r}"


def check_secret(workload, variable, expected):
    refs = [
        env.get("valueFrom", {}).get("secretKeyRef")
        for container in workload["spec"]["template"]["spec"]["containers"]
        for env in container.get("env") or ()
        if env["name"] == variable
    ]
    assert refs == [expected], (
        f"{workload['metadata']['name']}: {variable} references {refs!r}"
    )


def main():
    parser = argparse.ArgumentParser(description="Lint and render Dagster chart")
    parser.add_argument("--skip-chart-dependencies", action="store_true")
    args = parser.parse_args()
    if not args.skip_chart_dependencies:
        lock = yaml.safe_load((CHART / "Chart.lock").read_text())
        repository = next(
            dep["repository"]
            for dep in lock["dependencies"]
            if dep["name"] == "dagster"
        )
        subprocess.run(
            ["helm", "repo", "add", "dagster", repository, "--force-update"], check=True
        )
        subprocess.run(
            ["helm", "dependency", "build", str(CHART), "--skip-refresh"], check=True
        )
    subprocess.run(["helm", "lint", str(CHART), *HELM_ARGS], check=True)

    check_render("dagster")
    check_render(
        "analytics",
        "--set",
        "dagster.dagsterWebserver.service.port=8080",
        "--set-string",
        "dagster.global.postgresqlSecretName=custom-db,dagster.postgresql.existingSecret=custom-db",
        secret="custom-db",
        port=8080,
    )
    check_render(
        "external-db",
        "--set",
        "dagster.postgresql.enabled=false",
        "--set-string",
        "dagster.postgresql.postgresqlHost=postgres.example.test,dagster.global.postgresqlSecretName=external-db",
        external_host="postgres.example.test",
        secret="external-db",
    )
    mismatch = render(
        "mismatched-secret",
        "--set-string",
        "dagster.global.postgresqlSecretName=custom-db",
        check=False,
    )
    assert mismatch.returncode and "but bundled PostgreSQL uses" in mismatch.stderr, (
        f"Expected bundled PostgreSQL Secret mismatch error, got {mismatch.stderr!r}"
    )


if __name__ == "__main__":
    main()
