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
  Keycloak configured. A fresh install is tested on NIC v0.19.0
  (nebari-operator v0.2.0). The [integration workflow](.github/workflows/test-integration.yaml)
  records the operator version CI runs against.
- DNS for the Airflow, Marquez UI, and Marquez API hostnames pointing to the
  gateway, with the operator configured to issue TLS certificates for them.
- A default StorageClass for persistent volumes and capacity for Airflow,
  Marquez, and their databases. Use [the resource settings](values-hardened.yaml)
  as a starting point and size workers for your DAGs.
- A checkout of this repository, Helm, and `kubectl` access to create resources
  in the target namespace.
- A Marquez database password and a Keycloak user for validating access.
  Add Airflow users to the `airflow-admin`, `airflow-op`, `airflow-user` or `airflow-viewer`
  Keycloak group. Other users cannot sign in to Airflow; see
  [roles and groups](https://packs.nebari.dev/data-engineering-pack/airflow/#roles-and-groups).

### Install

This starts the Nebari demo profile with DAG GitSync and connection bootstrap
disabled, so it does not require the demo repository or its secrets.

```bash
helm repo add apache-airflow https://airflow.apache.org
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
  procedures; see [deployment profiles](https://packs.nebari.dev/data-engineering-pack/deployment/).
- Minimum cluster sizing has not been established. Resource needs depend on
  DAG concurrency, task memory, and metadata volume.
- Operator CI covers resource reconciliation. Browser login and group-based
  access must still be verified in the target environment using the
  [end-to-end validation procedure](https://packs.nebari.dev/data-engineering-pack/operations/#local-e2e-validation).
- Airflow and Marquez are the current tool integrations. Adding another tool
  requires integration work around the shared platform and metadata contracts.
- Every user who signs in to Airflow through Keycloak gets the `Admin` role in
  `values-nebari.yaml` (`airflow.keycloakWebSSO.defaultRole`). Keycloak group
  mappings do not narrow it yet, because the operator sends full group paths
  such as `/airflow-admin`
  ([#26](https://github.com/nebari-dev/data-engineering-pack/issues/26)).
  Set `defaultRole: Viewer` for shared clusters.
- Airflow does not trust private or self-signed certificate authorities by
  default. On such clusters, for example NIC with `certificate.type: selfsigned`,
  Airflow login fails with `CERTIFICATE_VERIFY_FAILED`
  ([#24](https://github.com/nebari-dev/data-engineering-pack/issues/24)).
- nebari-operator v0.2.0 creates per-app gateway listeners on port 443 and
  Keycloak redirect URIs without a port. On clusters whose gateway serves
  HTTPS on another port, the pack hostnames return 404 and login fails.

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

For ArgoCD bootstrap Job lifecycle and requirements, see
[deployment guidance](https://packs.nebari.dev/data-engineering-pack/deployment/#argocd--gitops).

## Documentation

[Pack documentation](https://packs.nebari.dev/data-engineering-pack/)

- [Quickstart](https://packs.nebari.dev/data-engineering-pack/quickstart/)
- [Installation](https://packs.nebari.dev/data-engineering-pack/installation/)
- [Local development](https://packs.nebari.dev/data-engineering-pack/local-development/)
- [Configuration reference](https://packs.nebari.dev/data-engineering-pack/configuration/)
- [Deployment profiles](https://packs.nebari.dev/data-engineering-pack/deployment/)
- [Airflow configuration](https://packs.nebari.dev/data-engineering-pack/airflow/)
- [Auth and NebariApp flow](https://packs.nebari.dev/data-engineering-pack/auth-flow/)
- [OpenLineage and Marquez](https://packs.nebari.dev/data-engineering-pack/lineage/)
- [Operations](https://packs.nebari.dev/data-engineering-pack/operations/)
- [Troubleshooting](https://packs.nebari.dev/data-engineering-pack/troubleshooting/)

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) for issue and pull request guidance.

## Repository Layout

- `templates/` - chart-owned Kubernetes resources and helpers
- `examples/` - ArgoCD, Airflow DAG and [data contract gated delivery](examples/ukeire/README.md) examples
- `ci/` - lint rules and CI coverage documentation
- `docs/` - Astro and Starlight source for the [docs site](https://packs.nebari.dev/data-engineering-pack/)
- `scripts/` - chart and example lint, operator and workload validation, browser checks, and backup helpers
- `values*.yaml` - install profiles and operational overlays
