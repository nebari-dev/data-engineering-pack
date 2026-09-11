# Contributing

Open an issue for a new capability or behavior change before starting a large PR.
Small fixes and documentation corrections can go straight to a PR. For bug
reports, include the pack revision, OS, Kubernetes and Helm versions, values
overrides, reproduction steps, and expected behavior. Remove credentials and
private data from logs and manifests.

## Development setup

Fork and clone the repository, then create a branch from `main`. Run commands
below from the repository root.

For chart changes, install Helm and kubeconform, then run:

```sh
python3 scripts/lint-chart.py
```

This builds chart dependencies, lints the chart, and checks rendered profiles.
For DAG or ArgoCD example changes, use Python 3.12 in a virtual environment and
install the pinned dependencies from the
[lint workflow](.github/workflows/lint.yaml), then run:

```sh
python -W error::DeprecationWarning scripts/lint-examples.py
```

Script regression tests require only Python's standard library and Bash:

```sh
python3 -m unittest discover -s tests -v
```

The OpenLineage script tests run on Linux and macOS with mocked Kubernetes and
HTTP calls. They do not require a cluster.

## Cluster validation

For workload changes, use a disposable cluster with Helm, `kubectl`, and `jq`:

```sh
scripts/validate-ci-smoke.sh
```

Check your current Kubernetes context first. This installs Airflow and Marquez
and deletes the test release and namespace on exit; do not target a namespace
containing work you need to keep. Set `CLEANUP=false` to retain the deployment.
The [smoke workflow](.github/workflows/smoke.yaml) shows the k3d setup.

For an existing development installation, emit and verify a lineage event with:

```sh
NAMESPACE=data-engineering RELEASE_NAME=data-eng scripts/emit-openlineage-smoke.sh
```

This needs Bash and `kubectl` on the host; Python runs inside the Airflow pod.
`OPENLINEAGE_RUN_ID` can supply a repeatable run ID; otherwise the pod generates
a UUID. See [CI coverage](ci/README.md) for operator checks and
[local end-to-end validation](docs/operations.md#local-e2e-validation) for NIC,
authentication, and browser checks.

## Pull requests

Describe the problem and intended behavior, link relevant issues, and keep the
change scoped. Add regression coverage for behavior changes and update affected
examples and documentation. Note any validation that could not be performed and
any compatibility or upgrade requirements. Never commit credentials or local
cluster configuration.
