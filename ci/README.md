# CI coverage

- [Lint](../.github/workflows/lint.yaml) runs script tests on Linux and macOS.
  It renders pack profiles and Dagster chart, verifies expected failures, imports example DAGs
  and validates Argo CD manifests. Kubeconform skips missing schemas.
- [Ukeire](../.github/workflows/ukeire.yaml) runs lint, base and Dagster unit tests,
  and PostgreSQL integration tests. On PRs, it also builds Ukeire’s Dagster image
  and checks that Dagster can load its definitions.
- [Smoke](../.github/workflows/smoke.yaml) installs Airflow and Marquez on k3d,
  runs one DAG and matches its run to Marquez lineage. It checks Marquez pod
  replacement after configuration changes and stability on unchanged upgrades.
- [NIC](../.github/workflows/test-integration.yaml) deploys pinned NIC release
  on kind and installs [Argo CD example](../examples/argocd/README.md) at
  tested commit. It checks NebariApp conditions, runs one DAG and matches
  its lineage, signs in to Airflow and Marquez through Keycloak, and checks
  Airflow role from Keycloak groups.

## Image publishing

Before first publish, restrict GitHub environment `ghcr` to branch `main`.
GitHub creates missing environments without protection rules.

GHCR creates private packages by default. After first push, anonymous
verification fails while package visibility remains private.
In GitHub Packages, set each new package to **Public**.

- `data-engineering-pack/airflow` for Airflow
- `data-engineering-pack/dagster` for Dagster and Ukeire

To test Keycloak login with published Airflow, run **NIC** on `main` with
`airflow_digest` from **Airflow image** run summary.
