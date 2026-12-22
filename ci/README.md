# CI coverage

- [Lint](../.github/workflows/lint.yaml) runs script tests on Linux and macOS.
  It renders pack profiles and Dagster chart, verifies expected failures, imports example DAGs
  and validates Argo CD manifests. Kubeconform skips missing schemas.
- [Ukeire](../.github/workflows/ukeire.yaml) runs lint and unit tests without
  Dagster, then runs all unit and integration tests with Dagster and PostgreSQL.
- [Smoke](../.github/workflows/smoke.yaml) installs Airflow and Marquez on k3d,
  runs one DAG and matches its run to Marquez lineage. It checks Marquez pod
  replacement after configuration changes and stability on unchanged upgrades.
- [Integration](../.github/workflows/test-integration.yaml) applies Services
  and three NebariApps on kind. It checks `Ready`, `RoutingReady`, `TLSReady`
  and `AuthReady` without starting Airflow or Marquez. Verify browser login
  and Airflow roles on target cluster.
