# data-engineering-pack

> **Experimental** — for contributor development. Installation and behavior are
> not yet guaranteed. See the [maturity levels](https://github.com/nebari-dev/software-pack-template/blob/main/docs/release-readiness-checklist.md#maturity-levels).

A Nebari software pack for standing up a data-engineering workspace with
orchestration, lineage, metadata, and Nebari-native access patterns.

The pack is organized around data-engineering concerns rather than a fixed
toolset. It is intentionally modular: operators can enable or disable individual
components, and integrations should use open standards such as OpenLineage so
tools serving the same concern can be interchanged as the pack evolves. Airflow
is the current orchestration engine; the pack is intended to support other
orchestrators too.

## Components

### Orchestration

Apache Airflow for workflow scheduling, task execution, and an operator UI.

### Lineage and metadata

Marquez for metadata storage and lineage exploration, with OpenLineage defaults
for events describing jobs, runs, datasets, and dependencies.

### Platform access

NebariApp integration for service discovery, gateway routing, TLS, health checks,
and Keycloak-backed authentication.

### Deployment and operations

Demo, hardened, GitOps, and production-oriented profiles, including support for
managed databases and Kubernetes Secrets.

## Component Configuration

Components are controlled independently:

```yaml
airflow:
  enabled: true

marquez:
  enabled: true

nebariapp:
  enabled: true
  airflow:
    enabled: true
  marquez:
    enabled: true
```

If a backend component is disabled, disable its matching `nebariapp` route too
unless that route points at an externally managed service.

The default Nebari-facing endpoints are:

- `https://airflow.<global.nebari.baseDomain>/`
- `https://lineage.<global.nebari.baseDomain>/`

`global.nebari.baseDomain` has no default. Set it, or set explicit hostnames
under `nebariapp.<component>.hostname`.

## Quick Start

### Prerequisites

- A Nebari/NIC cluster with the Nebari operator, gateway, cert-manager, and
  Keycloak configured. The [integration workflow](.github/workflows/test-integration.yaml)
  records the operator compatibility target.
- DNS for the Airflow, Marquez UI, and Marquez API hostnames pointing to the
  gateway, with the operator configured to issue TLS certificates for them.
- A default StorageClass for persistent volumes and capacity for Airflow,
  Marquez, and their databases. Use [the resource settings](values-hardened.yaml)
  as a starting point and size workers for your DAGs.
- A checkout of this repository, Helm, and `kubectl` access to create resources
  in the target namespace.
- A Marquez database password and a Keycloak user for validating access.
  Review [Airflow role mapping](docs/airflow.md) before granting users access:
  the demo profile assigns the Airflow Admin role by default.

### Install

This starts the Nebari demo profile with DAG GitSync and connection bootstrap
disabled, so it does not require the demo repository or its secrets.

```bash
helm repo add apache-airflow https://airflow.apache.org
helm repo add bitnami https://charts.bitnami.com/bitnami
helm dependency build charts/marquez
helm dependency build .

kubectl create namespace data-engineering --dry-run=client -o yaml | kubectl apply -f -
kubectl label namespace data-engineering nebari.dev/managed=true --overwrite

helm upgrade --install data-eng . \
  --namespace data-engineering \
  -f values-nebari.yaml \
  --set global.nebari.baseDomain=<nebari-base-domain> \
  --set airflow.dags.gitSync.enabled=false \
  --set airflow.connections.enabled=false \
  --set marquez.postgresql.auth.password=<marquez-password>
```

To load your DAGs, configure and enable `airflow.dags.gitSync` with your repository,
revision, and DAG directory. For private repositories, create the GitSync
credentials secret referenced by `airflow.dags.gitSync.credentialsSecret`.
Private GitHub organizations that
disable deploy keys should use HTTPS credentials from a fine-scoped token or a
GitHub App installation token.

For ArgoCD deployment, use the [Application example](examples/argocd/README.md).

## Known Limitations

- The demo profile stores state in the cluster and is not a production setup.
  Production profiles require external databases, durable secrets, and backup
  procedures; see [deployment profiles](docs/deployment.md).
- Minimum cluster sizing has not been established. Resource needs depend on
  DAG concurrency, task memory, and metadata volume.
- Operator CI covers resource reconciliation. Browser login and group-based
  access must still be verified in the target environment using the
  [end-to-end validation procedure](docs/operations.md#local-e2e-validation).
- Airflow and Marquez are the current tool integrations. Adding another tool
  requires integration work around the shared platform and metadata contracts.

## Profiles

- `values-nebari.yaml` - Nebari demo profile with Airflow app-native Keycloak
  SSO, DAG GitSync, and in-cluster Marquez PostgreSQL.
- `values-hardened.yaml` - generic hardened baseline with resource requests and
  limits.
- `values-gitops.yaml` - deterministic GitOps values that rely on externally
  created secrets.
- `values-argocd.yaml`: ArgoCD bootstrap Job lifecycle. Load after selected
  deployment profiles.
- `values-production.yaml` - production-oriented profile with digest-pinned
  images, external Airflow and Marquez state, and stricter validation.
- `values-reference-production.yaml` - renderable production reference without
  local test values.
- `values-ci-smoke.yaml` - CI-only k3d smoke-test profile.
- `values-ci-integration.yaml` - operator integration overrides for the CI profiles.

ArgoCD deployments use `values-argocd.yaml` for migration and optional user
creation Jobs. Migration runs alongside database resources in sync wave `0`.
User creation runs in wave `1` after migration and workload readiness.
Successful hooks disappear through Argo cleanup. Failed hooks remain available
until next synchronization. See [deployment profiles](docs/deployment.md).

## Documentation

[Pack documentation](https://nebari-dev.github.io/data-engineering-pack/docs/)

- [Deployment profiles](docs/deployment.md)
- [Airflow configuration](docs/airflow.md)
- [Auth and NebariApp flow](docs/auth-flow.md)
- [OpenLineage and Marquez](docs/lineage.md)
- [Operations](docs/operations.md)
- [Troubleshooting](docs/troubleshooting.md)

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) for issue and pull request guidance.

## Repository Layout

- `templates/` - chart-owned Kubernetes resources and helpers
- `examples/` - ArgoCD, Airflow DAG and [data contract gated delivery](examples/ukeire/README.md) examples
- `ci/` - lint rules and CI coverage documentation
- `scripts/` - chart and example lint, operator and workload validation, browser checks, and backup helpers
- `values*.yaml` - install profiles and operational overlays
