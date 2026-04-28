# nebari-data-engineering-pack

A modular Nebari software pack for data-engineering platforms.

The goal of this pack is to provide a Nebari-native deployment pattern for data
pipeline tools, lineage services, authenticated user-facing endpoints, and
production-ready operational defaults. The current chart ships with Airflow and
Marquez integrations, but the pack is intentionally structured so components can
be enabled, disabled, or extended over time.

## Current Components

The default profile can deploy:

- a pipeline orchestration runtime and UI, currently Airflow
- OpenLineage event emission from enabled pipeline tools
- a lineage backend and UI, currently Marquez
- NebariApp routes for user-facing endpoints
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
databases/secrets and away from runtime dependency installation.

## Quick Start

Prerequisites:

- a Nebari/NIC cluster with nebari-operator, Envoy Gateway, cert-manager, and Keycloak
- Helm and kubectl configured for the target cluster
- a namespace labeled for Nebari management
- a strong Marquez PostgreSQL password when using the default in-cluster Marquez database

```bash
helm repo add apache-airflow https://airflow.apache.org
helm dependency build .

kubectl create namespace data-engineering --dry-run=client -o yaml | kubectl apply -f -
kubectl label namespace data-engineering nebari.dev/managed=true --overwrite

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
```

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

### Validate Lineage In The Browser

```bash
./scripts/emit-openlineage-smoke.sh

EXPECT_MARQUEZ_TEXT=nebari_pack_smoke \
NEBARI_BASE_DOMAIN=<nebari-base-domain> \
./scripts/validate-nebari-browser.cjs
```

## More Documentation

- [Deployment profiles](docs/deployment.md)
- [Airflow configuration](docs/airflow.md)
- [Auth and NebariApp flow](docs/auth-flow.md)
- [OpenLineage and Marquez](docs/lineage.md)
- [Troubleshooting](docs/troubleshooting.md)

## Main Files

- `Chart.yaml` - chart metadata and dependencies
- `values.yaml` - default component, OpenLineage, and NebariApp values
- `values-nebari.yaml` - Nebari demo profile
- `values-hardened.yaml` - hardened generic baseline
- `values-gitops.yaml` - deterministic GitOps profile
- `values-production.yaml` - production-oriented external-service profile
- `templates/` - chart-owned Kubernetes resources and helpers
- `examples/` - ArgoCD, sample Airflow DAGs, and software-pack examples
- `scripts/` - browser validation and OpenLineage smoke-test helpers

## Notes

- This repo still contains the original software-pack template examples under `examples/`.
- `openmetadata` is included as a placeholder values section (`openmetadata.enabled=false`) for future extension.
