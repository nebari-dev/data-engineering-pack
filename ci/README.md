# CI coverage

The lint workflow imports every DAG under `examples/airflow-dags` using Airflow
and its matching Python constraints. It validates the ArgoCD examples against the
Application schema, renders their referenced values and inline Helm configuration,
and validates the generated Kubernetes resources. Dependency versions are pinned
in the [lint workflow](../.github/workflows/lint.yaml) and
[example validation script](../scripts/lint-examples.py).

The NebariApp integration workflow follows the kind, MetalLB, gateway,
cert-manager, and Keycloak setup in [software-pack-template](https://github.com/nebari-dev/software-pack-template/blob/4e50cd03439bceb0574c1cde7adf6bda8341ed66/.github/workflows/test-integration.yaml).
The [integration workflow](../.github/workflows/test-integration.yaml) pins the
operator release and its development setup scripts. Update both references together
when changing the compatibility target.
The operator uses the development CA issuer to exercise per-app TLS certificates.

It renders the pack with the Nebari and CI smoke profiles, re-enables NebariApp,
and applies the chart's Services and all three NebariApps. Each app must reach
`Ready`, `RoutingReady`, `TLSReady`, and `AuthReady` within the configured waits.
This exercises service references, TLS, routing, and Keycloak client provisioning
without starting Airflow or Marquez workloads. The separate Smoke workflow covers
workload health and lineage; browser login remains in the local Nebari end-to-end
validation script. Integration failures print resource status, events, and operator
logs before deleting the ephemeral cluster.
