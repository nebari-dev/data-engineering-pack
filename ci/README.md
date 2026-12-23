# CI coverage

- [Lint](../.github/workflows/lint.yaml) runs script tests on Linux and macOS.
  It renders pack profiles and Dagster chart, verifies expected failures, imports example DAGs
  and validates Argo CD manifests. Kubeconform skips missing schemas.
- [Ukeire](../.github/workflows/ukeire.yaml) runs lint and base unit tests,
  then installs Dagster and runs Dagster unit tests and all PostgreSQL integration tests.
- [Smoke](../.github/workflows/smoke.yaml) installs Airflow and Marquez on k3d,
  runs one DAG and matches its run to Marquez lineage. It checks Marquez pod
  replacement after configuration changes and stability on unchanged upgrades.
- [Integration](../.github/workflows/test-integration.yaml) applies Services
  and three NebariApps on kind. It checks `Ready`, `RoutingReady`, `TLSReady`
  and `AuthReady` without starting Airflow or Marquez. Verify browser login
  and Airflow roles on target cluster.

## Image publishing

To restrict deployments to `main` in GitHub settings, create environment `ghcr` under
**Settings → Environments**. Under **Deployment branches and tags**, choose
**Selected branches and tags** and add branch rule `main`. GitHub creates
missing environments without protection rules.
