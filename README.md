# nebari-data-engineering-pack

A modular Nebari software pack for data-engineering platforms.

The goal of this pack is to provide a Nebari-native deployment pattern for
modular data engineering services, including pipeline orchestration, lineage
and metadata, workflow-adjacent platform services, and production-ready
operational defaults.
The pack is modular: data-engineering components can be enabled, disabled, or
extended over time.

## Current Components

The default profile can deploy:

- a pipeline orchestration runtime and UI, currently Airflow
- OpenLineage event emission from enabled pipeline tools
- a lineage backend and UI, currently Marquez
- NebariApp routes and auth for enabled user-facing services
- optional NetworkPolicies, GitOps profiles, and production-oriented values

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

If you disable a component, disable its NebariApp route as well unless you are
pointing that route at a service you manage separately.

## Core Standards & Concepts

- NebariApp resources describe how enabled service UIs are exposed through
  Nebari gateway routing, TLS, auth, and Launchpad metadata.
- OpenLineage is the lineage event standard used by pipeline tools to describe
  jobs, runs, datasets, and dependencies to lineage backends.
- Helm values are the primary interface for enabling components, choosing
  deployment profiles, and connecting to externally managed services.
- GitOps deployments should render deterministically and keep runtime assets,
  such as DAGs, sourced from version-controlled repositories.
- Production deployments should use Kubernetes Secrets and externally managed
  databases where appropriate instead of embedding credentials or relying on
  chart-managed databases; the platform services that own those external stores
  also own backup, restore, and retention procedures.

## What Gets Deployed

With the default Nebari profile, users get two browser endpoints:

- `https://airflow.<global.nebari.baseDomain>/`
- `https://lineage.<global.nebari.baseDomain>/`

The exact resource set depends on enabled components and selected values files.
At a high level:

- Airflow provides workflow orchestration, DAG execution, and the Airflow UI.
- OpenLineage settings configure lineage emission from Airflow.
- Marquez stores and visualizes lineage metadata.
- NebariApp resources let Nebari expose endpoints through gateway routing, TLS,
  auth, and Launchpad metadata.

Production profiles move Airflow and Marquez toward externally managed
databases/secrets and away from runtime dependency installation. See
[Operations](docs/operations.md) for the backup boundaries and controlled
migration workflow.

## Quick Start

Prerequisites:

- a Nebari/NIC cluster with nebari-operator, Envoy Gateway, cert-manager, and Keycloak
- Helm and kubectl configured for the target cluster
- a namespace labeled for Nebari management
- a strong Marquez PostgreSQL password when using the default in-cluster Marquez database
- HTTPS Git credentials with read access to the private DAG repository
- Airflow connection URIs for Trino and local S3-compatible object storage

```bash
helm repo add apache-airflow https://airflow.apache.org
helm dependency build .

kubectl create namespace data-engineering --dry-run=client -o yaml | kubectl apply -f -
kubectl label namespace data-engineering nebari.dev/managed=true --overwrite

kubectl -n data-engineering create secret generic airflow-git-https-secret \
  --from-literal=GITSYNC_USERNAME=<github-username-or-x-access-token> \
  --from-literal=GITSYNC_PASSWORD=<fine-scoped-token-or-github-app-installation-token> \
  --from-literal=GIT_SYNC_USERNAME=<github-username-or-x-access-token> \
  --from-literal=GIT_SYNC_PASSWORD=<fine-scoped-token-or-github-app-installation-token>

kubectl -n data-engineering create secret generic airflow-demo-connections \
  --from-literal=AIRFLOW_CONN_TRINO_DEFAULT=<trino-connection-uri> \
  --from-literal=AIRFLOW_CONN_MINIO_S3='aws://minioadmin:minioadmin@?endpoint_url=http%3A%2F%2Fminio.dev.svc.cluster.local%3A9000&region_name=us-east-1&bucket=iceberg'

helm upgrade --install data-eng . \
  --namespace data-engineering \
  -f values-nebari.yaml \
  --set global.nebari.baseDomain=<nebari-base-domain> \
  --set marquez.postgresql.auth.password=<marquez-password>
```

`global.nebari.baseDomain` intentionally has no default. Set it, or set explicit
hostnames under `nebariapp.<component>.hostname`.

## Common Examples

### Enable DAG GitSync

```yaml
airflow:
  dags:
    gitSync:
      enabled: true
      repo: https://github.com/YOUR-ORG/YOUR-AIRFLOW-DAGS.git
      branch: main
      subPath: dags
      credentialsSecret: airflow-git-https-secret
```

For private GitHub organizations that disable deploy keys, back
`credentialsSecret` with HTTPS credentials from a fine-scoped token or GitHub
App installation token.

### Disable Airflow

```yaml
airflow:
  enabled: false
nebariapp:
  airflow:
    enabled: false
```

### Disable Marquez

```yaml
marquez:
  enabled: false
nebariapp:
  marquez:
    enabled: false
```

If Airflow remains enabled while Marquez is disabled, configure Airflow to emit
OpenLineage events to an external backend, or disable OpenLineage in Airflow.

### Use Managed PostgreSQL For Marquez

```yaml
marquez:
  postgresql:
    enabled: false
  externalDatabase:
    enabled: true
    host: postgres.example.com
    port: 5432
    database: marquez
    username: marquez
    sslMode: require
    existingSecretName: marquez-external-db
    passwordSecretKey: password
```

## More Documentation

- [Deployment profiles](docs/deployment.md)
- [Airflow configuration](docs/airflow.md)
- [Auth and NebariApp flow](docs/auth-flow.md)
- [OpenLineage and Marquez](docs/lineage.md)
- [Operations](docs/operations.md)
- [Troubleshooting](docs/troubleshooting.md)

## Repo Organization

- `Chart.yaml` - chart metadata and dependencies
- `values.yaml` - default component, OpenLineage, and NebariApp values
- `values-nebari.yaml` - Nebari demo profile
- `values-hardened.yaml` - hardened generic baseline
- `values-gitops.yaml` - deterministic GitOps profile
- `values-production.yaml` - production-oriented external-service profile with
  official digest-pinned images
- `values-reference-production.yaml` - complete renderable reference production
  profile without local test values
- `values-ci-smoke.yaml` - CI-only profile for k3d/kind smoke validation
- `templates/` - chart-owned Kubernetes resources and helpers
- `examples/` - ArgoCD application example and sample Airflow DAGs
- `scripts/` - browser validation and OpenLineage smoke-test helpers

## Notes

- `openmetadata` is included as a placeholder values section (`openmetadata.enabled=false`) for future extension.
