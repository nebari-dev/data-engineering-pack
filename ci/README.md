# CI coverage

The lint workflow also runs the smoke-script regression tests on Linux and
macOS. These use mocked Kubernetes and HTTP calls to check UUID generation and
explicit run-ID overrides without a cluster or host UUID utilities.

Chart lint checks bundled Marquez dependency names and versions against
`charts/marquez/Chart.lock` before building root dependencies.

Lint imports DAGs from `examples/airflow-dags` and optional `examples/*/dags` directories using
Airflow and matching Python constraints. It validates the ArgoCD examples against the
Application schema, renders their referenced values and inline Helm configuration,
and validates built-in Kubernetes resources with kubeconform. That step skips
custom-resource schemas; NebariApp admission and reconciliation are exercised
against the operator in the integration job. Dependency versions are pinned
in the [lint workflow](../.github/workflows/lint.yaml) and
[example validation script](../scripts/lint-examples.py).

Workflows own checkout, tool installation, cluster creation, and teardown.
Scripts own dependency setup and pack validation. Checks also run locally.
Lint builds chart dependencies once in `scripts/lint-chart.py`. Example validation
reuses them with `--skip-chart-dependencies`. Standalone example validation builds
dependencies by default. It also checks Airflow version consistency across profiles
and installed lint environment.

The NebariApp integration setup follows the kind, MetalLB, gateway,
cert-manager, and Keycloak setup in [software-pack-template](https://github.com/nebari-dev/software-pack-template/blob/4e50cd03439bceb0574c1cde7adf6bda8341ed66/.github/workflows/test-integration.yaml).
The [integration workflow](../.github/workflows/test-integration.yaml) pins the
operator release and its development setup scripts. Update both references together
when changing the compatibility target.
The operator uses the development CA issuer to exercise per-app TLS certificates.

It layers the Nebari, CI smoke, and CI integration profiles,
and applies the chart's Services and all three NebariApps. Each app must reach
`Ready`, `RoutingReady`, `TLSReady`, and `AuthReady` within the configured waits.
This exercises service references, TLS, routing, and Keycloak client provisioning
without starting Airflow or Marquez workloads. The separate Smoke workflow covers
workload health and lineage; browser login remains in the local Nebari end-to-end
validation script. Integration failures print resource status, events, and operator
logs before deleting the ephemeral cluster.

The standalone smoke job uses one k3d node to avoid duplicate image storage and
reserves runner disk space before creating it. Deployment, readiness, DAG execution
and Marquez lineage polling share configured `TIMEOUT_SECONDS` deadline. Readiness
waits stop early for node pressure, failed jobs, or exceeded deployment deadlines.
Superseded smoke and operator runs are cancelled when a newer commit arrives.
CI deletes the disposable cluster directly instead of waiting for a redundant Helm
uninstall first; the script still cleans up its release when used locally.
Overall job limit, including setup, diagnostics and teardown, is configured in
[Smoke workflow](../.github/workflows/smoke.yaml).
