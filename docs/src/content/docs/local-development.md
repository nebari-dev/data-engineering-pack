---
title: Local Development
description: "Run the pack on a local cluster and run the same checks CI runs."
---

This page is for contributors changing the chart, the profiles, the scripts, or
these docs. Workflows in CI only install tools and create clusters. The checks
themselves live in `scripts/`, so you can run each one locally.

## Tools

- `helm` 3.18 or later
- `kubectl`
- [k3d](https://k3d.io) for the standalone smoke test, or
  [kind](https://kind.sigs.k8s.io) for the NebariApp integration test
- Python 3.12 with `PyYAML` for the lint scripts
- [kubeconform](https://github.com/yannh/kubeconform) for the chart and
  example lint scripts
- Node.js 22.23.4 or later for the docs site and the browser check
- Docker with about 20 GiB free disk for a full Airflow and Marquez install

## Build chart dependencies

```bash
helm repo add apache-airflow https://airflow.apache.org
helm repo add bitnami https://charts.bitnami.com/bitnami
helm dependency build charts/marquez
helm dependency build .
```

Marquez is vendored under `charts/marquez`. Its local changes are recorded in
[`charts/marquez/UPSTREAM.md`](https://github.com/nebari-dev/data-engineering-pack/blob/main/charts/marquez/UPSTREAM.md).
Update that file when you change the vendored chart.

## Lint the chart

```bash
python -m pip install PyYAML==6.0.3
scripts/lint-chart.py
helm package .
```

`lint-chart.py` renders the chart across the profiles and checks the rules the
chart depends on. `templates/validate.yaml` adds render-time guards, so a bad
value combination fails at `helm template` with a message that names the fix.

The example linter imports every DAG under `examples/airflow-dags` with the
pinned Airflow version and validates the Argo CD example. It needs Airflow
installed. See the
[lint workflow](https://github.com/nebari-dev/data-engineering-pack/blob/main/.github/workflows/lint.yaml)
for the exact install command, then run:

```bash
python -W error::DeprecationWarning scripts/lint-examples.py
```

## Script tests

```bash
python -m unittest discover -s tests -v
```

These run with mocked Kubernetes and HTTP calls. No cluster is needed.

## Run the pack without Nebari

The smoke script installs the chart with `values-ci-smoke.yaml`, which turns off
`NebariApp`. It waits for Airflow and Marquez, checks their health from inside
the cluster, sends an OpenLineage event, and uninstalls.

```bash
k3d cluster create nebari-data-eng-smoke --agents 0 --wait
scripts/validate-ci-smoke.sh
```

Set `CLEANUP=false` to keep the install for inspection. Run
`scripts/validate-ci-smoke.sh --help` for the other overrides.

To reach the UIs, port-forward the Services:

```bash
kubectl -n data-engineering-smoke port-forward svc/data-eng-api-server 8080:8080
kubectl -n data-engineering-smoke port-forward svc/data-eng-marquez-web 3000:80
```

## Check NebariApp reconciliation

The integration test runs the Nebari operator on kind with MetalLB, Envoy
Gateway, cert-manager, and Keycloak, then asserts that all three `NebariApp`
resources reach `Ready`, `RoutingReady`, `TLSReady`, and `AuthReady`. It does
not start Airflow or Marquez.

```bash
git clone https://github.com/nebari-dev/nebari-operator.git .worktrees/nebari-operator
kind create cluster --name pack-integration
OPERATOR_REF=v0.1.0-alpha.19 bash scripts/setup-ci-nebariapp.sh
python scripts/validate-ci-nebariapp.py
```

Use the `OPERATOR_REF` and the operator commit pinned in the
[integration workflow](https://github.com/nebari-dev/data-engineering-pack/blob/main/.github/workflows/test-integration.yaml)
so your run matches CI.

## Validate on a real Nebari cluster

Browser login only gets tested against a real cluster. The end-to-end wrapper
installs from your working tree, logs in to Airflow and Marquez with
Playwright, upgrades, checks again, and uninstalls:

```bash
NEBARI_BASE_DOMAIN=<nebari-base-domain> \
./scripts/validate-nebari-e2e.sh
```

See [Local E2E Validation](/operations/#local-e2e-validation) for the options,
and [ArgoCD / GitOps](/deployment/#argocd--gitops) for the Argo CD variant.

## Work on the docs

The docs site is an [Astro](https://astro.build) project in `docs/`, using the
shared [`@nebari/starlight`](https://github.com/nebari-dev/starlight) theme.

```bash
cd docs
npm ci
npm run dev
```

The dev server runs at `http://localhost:4321/`. Pages live in
`docs/src/content/docs/`. The sidebar is set in `docs/astro.config.mjs`.

Before you push, run the same checks CI runs:

```bash
BASE=/data-engineering-pack/ npm run build
BASE=/data-engineering-pack/ SKIP_BUILD=1 bash ../scripts/check-links.sh
```

Write internal links as root-relative paths such as `/airflow/`. Starlight
adds the `/data-engineering-pack/` prefix in production builds.
