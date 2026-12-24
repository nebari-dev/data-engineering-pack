---
title: Local Development
description: "Run the pack on a local cluster and run the same checks CI runs."
---

## Tools

- Bash, Helm 3.19 or later and `kubectl`
- Python, `PyYAML` and [kubeconform](https://github.com/yannh/kubeconform) for chart lint
- Docker, `jq` and [k3d](https://k3d.io) for standalone smoke
- Node.js and npm for docs

See [tool versions](https://github.com/nebari-dev/data-engineering-pack#versions).

## Build chart dependencies

For manual rendering, build from repository root. Chart lint and smoke run this step automatically.

```bash
bash scripts/build-chart-dependencies.sh
```

Marquez is vendored under `charts/marquez`. Its local changes are recorded in
[`charts/marquez/UPSTREAM.md`](https://github.com/nebari-dev/data-engineering-pack/blob/main/charts/marquez/UPSTREAM.md).
Update that file when you change the vendored chart.

## Lint the chart

```bash
scripts/lint-chart.py
python scripts/lint-dagster-chart.py
```

Chart lint builds dependencies and checks rendered profiles and expected
failures. Example lint imports DAGs from `examples/airflow-dags` and optional
`examples/*/dags` directories. It also validates Argo CD manifests.
Install Airflow and Python dependencies using
[lint workflow](https://github.com/nebari-dev/data-engineering-pack/blob/main/.github/workflows/lint.yaml)
constraints, then reuse chart dependencies from previous step.

```bash
python -W error::DeprecationWarning scripts/lint-examples.py --skip-chart-dependencies
```

## Script tests

```bash
python -m unittest discover -s tests -v
```

Script tests run without Kubernetes.

## Run the pack without Nebari

Smoke installs `values-ci-smoke.yaml` without NebariApps. It checks
workload health, direct lineage ingestion, Airflow DAG execution,
matching Marquez lineage and Marquez configuration rollouts.

Use disposable cluster. Default cleanup removes release and namespace.

```bash
k3d cluster create nebari-data-eng-smoke --agents 0 --wait
scripts/validate-ci-smoke.sh
```

For inspection, prefix smoke command with `CLEANUP=false`. Run each
port forward in its own terminal.

```bash
kubectl -n data-engineering-smoke port-forward svc/data-eng-api-server 8080:8080
kubectl -n data-engineering-smoke port-forward svc/data-eng-marquez-web 3000:80
```

After inspection, run `k3d cluster delete nebari-data-eng-smoke`.

## Run integration checks

CI deploys released NIC with
[deploy-nebari-action](https://github.com/nebari-dev/deploy-nebari-action) and
installs Argo CD example at tested commit. To repeat on disposable NIC cluster,
confirm hostnames resolve to gateway and [set up Playwright](/operations/#browser-validation).
Validation creates Keycloak test user.

```bash
NEBARI_BASE_DOMAIN=nebari.local \
  REPO_URL=https://github.com/nebari-dev/data-engineering-pack.git \
  bash scripts/prepare-ci-argocd.sh /tmp/application.yaml
kubectl apply -f /tmp/application.yaml
NEBARI_BASE_DOMAIN=nebari.local bash scripts/validate-ci-nic-e2e.sh
```

Set `spec.source.targetRevision` to a pushed commit before applying.

## Validate on a real Nebari cluster

Use [browser validation](/operations/#browser-validation) on existing installs.
Reserve [install and upgrade tests](/operations/#local-e2e-validation) and
[Argo CD checks](/deployment/#argocd--gitops) for disposable clusters.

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
