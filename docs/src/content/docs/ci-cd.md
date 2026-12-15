---
title: CI/CD and Releasing
description: "What each CI workflow checks, and how chart releases and docs deploys happen."
---

## Workflows

All workflows live in
[`.github/workflows`](https://github.com/nebari-dev/data-engineering-pack/tree/main/.github/workflows).
They install tools and create clusters. The checks live in `scripts/` so you can
run them locally. See [Local Development](/local-development/).

| Workflow | Runs on | What it checks |
| --- | --- | --- |
| **Lint** (`lint.yaml`) | Pack code, example DAGs and Argo CD manifests | Script unit tests on Linux and macOS. `scripts/lint-chart.py`. Imports example DAGs with pinned Airflow. Validates Argo CD examples and runs kubeconform on rendered manifests. Packages chart. |
| **Smoke** (`smoke.yaml`) | Changes to the chart, profiles, scripts, or example DAGs | Installs the chart on a one-node k3d cluster with `values-ci-smoke.yaml`, waits for Airflow and Marquez, checks health, and sends an OpenLineage event. Seven-minute readiness deadline. |
| **Integration Test (NebariApp)** (`test-integration.yaml`) | Same paths as Smoke, plus manual runs | Runs the Nebari operator on kind with Envoy Gateway, cert-manager, and Keycloak. Asserts all three `NebariApp` resources reach `Ready`, `RoutingReady`, `TLSReady`, and `AuthReady`. Does not start workloads. |
| **Ukeire** (`ukeire.yaml`) | Changes under `examples/ukeire` except README and docs | Lint and unit tests without Dagster, then Dagster adapter checks with PostgreSQL. |
| **Docs** (`docs.yml`) | Changes under `docs/` | Unit tests, Astro build, internal link check, and a Cloudflare Pages deploy. |
| **Docs preview cleanup** (`docs-preview-cleanup.yml`) | A PR closes | Deletes that branch's Cloudflare Pages preview deployments. |
| **Release Chart** (`release.yaml`) | Push to `main` that changes `Chart.yaml` or `Chart.lock`, or manual | Packages the chart and creates a GitHub release. |

Smoke and Integration cancel superseded runs when a newer commit lands on the
same PR. [`ci/README.md`](https://github.com/nebari-dev/data-engineering-pack/blob/main/ci/README.md)
has more detail on what each check does and does not cover.

### What CI does not cover

- Browser login and group-based access. Run
  [Local E2E Validation](/operations/#local-e2e-validation) against a real
  cluster.
- Argo CD sync behavior. Run `scripts/validate-local-argocd.sh`. See
  [ArgoCD / GitOps](/deployment/#argocd--gitops).
- Production profiles against real external databases and secrets.

## Releasing the chart

1. Update `version` in `Chart.yaml`. Use a SemVer pre-release suffix, such as
   `0.1.0-alpha.2`, while the pack is experimental.
2. If dependencies changed, rebuild and commit `Chart.lock`.
3. Add an entry to
   [`CHANGELOG.md`](https://github.com/nebari-dev/data-engineering-pack/blob/main/CHANGELOG.md).
4. Merge to `main`.

The Release Chart workflow then builds dependencies, packages the chart, and
creates a GitHub release named `nebari-data-engineering-pack-<version>` with the
`.tgz` attached and generated notes. It skips the release if one with that name
already exists, so re-running is safe.

The chart is not yet pushed to a Helm repository. See
[issue #6](https://github.com/nebari-dev/data-engineering-pack/issues/6).

## Docs deploys

The docs site deploys to the `data-engineering-pack` Cloudflare Pages project.

- **Pull requests** from branches in this repository build with `BASE=/` and
  deploy a preview to `https://<branch>.data-engineering-pack.pages.dev`. The
  workflow comments the preview URL on the PR. PRs from forks build and check
  links but do not deploy.
- **Merges to `main`** build with `BASE=/data-engineering-pack/` and deploy to
  production. [packs.nebari.dev](https://packs.nebari.dev/data-engineering-pack/)
  proxies that path to the Pages project.
- **Closed PRs** have their previews deleted by the cleanup workflow.

The workflows need the `CLOUDFLARE_API_TOKEN` and `CLOUDFLARE_ACCOUNT_ID`
repository secrets.
