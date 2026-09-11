#!/usr/bin/env python3
"""Check chart-rendered NebariApps against a real operator in an ephemeral cluster."""

import subprocess
import yaml

NAMESPACE = "data-engineering-integration"
RELEASE = "data-eng"


def run(*args, **kwargs):
    return subprocess.run(args, check=True, text=True, **kwargs)


def main():
    run("kubectl", "create", "namespace", NAMESPACE)
    run("kubectl", "label", "namespace", NAMESPACE, "nebari.dev/managed=true")
    rendered = run(
        "helm", "template", RELEASE, ".", "--namespace", NAMESPACE,
        "-f", "values-nebari.yaml", "-f", "values-ci-smoke.yaml",
        "--set", "nebariapp.enabled=true",
        "--set", "global.nebari.baseDomain=nebari.local",
        capture_output=True,
    )
    resources = [doc for doc in yaml.safe_load_all(rendered.stdout) if doc]
    apps = [doc for doc in resources if doc["kind"] == "NebariApp"]
    expected = {f"{RELEASE}-nebari-data-engineering-pack-{suffix}"
                for suffix in ("airflow", "marquez", "marquez-api")}
    if len(apps) != 3 or {app["metadata"]["name"] for app in apps} != expected:
        raise AssertionError("Expected the Airflow, Marquez UI, and Marquez API NebariApps")
    # The operator validates Service references, routing, TLS and OIDC provisioning.
    # Workload health and lineage are exercised separately by the Smoke workflow.
    services = [doc for doc in resources if doc["kind"] == "Service"]
    run("kubectl", "apply", "-n", NAMESPACE, "-f", "-",
        input=yaml.safe_dump_all(services + apps))
    for name in sorted(expected):
        for condition in ("Ready", "RoutingReady", "TLSReady", "AuthReady"):
            run("kubectl", "wait", "-n", NAMESPACE, f"nebariapp/{name}",
                f"--for=condition={condition}", "--timeout=180s")


if __name__ == "__main__":
    main()
