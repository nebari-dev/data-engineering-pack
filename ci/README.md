# CI coverage

- [Lint](../.github/workflows/lint.yaml) runs script tests on Linux and macOS.
  It renders chart profiles, verifies expected failures, imports example DAGs
  and validates Argo CD manifests. Kubeconform skips missing schemas.
- [Smoke](../.github/workflows/smoke.yaml) installs Airflow and Marquez on k3d,
  runs one DAG and matches its run to Marquez lineage. It checks Marquez pod
  replacement after configuration changes and stability on unchanged upgrades.
- [Integration](../.github/workflows/test-integration.yaml) deploys released
  NIC on kind and installs the [Argo CD example](../examples/argocd/README.md)
  at the tested commit. It checks NebariApp conditions, runs one DAG and
  matches its lineage, signs in to Launchpad, Airflow and Marquez through
  Keycloak, and checks the Airflow role from Keycloak groups.
