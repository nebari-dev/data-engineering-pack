# CI coverage

- [Lint](../.github/workflows/lint.yaml) runs script tests on Linux and macOS.
  It renders chart profiles, verifies expected failures, imports example DAGs
  and validates Argo CD manifests. Kubeconform skips missing schemas.
- [Smoke](../.github/workflows/smoke.yaml) installs Airflow and Marquez on k3d,
  runs one DAG and matches its run to Marquez lineage. It checks Marquez pod
  replacement after configuration changes and stability on unchanged upgrades.
- [NIC](../.github/workflows/test-integration.yaml) deploys pinned NIC release
  on kind and installs [Argo CD example](../examples/argocd/README.md) at
  tested commit. It checks NebariApp conditions, runs one DAG and matches
  its lineage, signs in to Airflow and Marquez through Keycloak, and checks
  Airflow role from Keycloak groups.
