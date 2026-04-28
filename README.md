# nebari-data-engineering-pack

A Nebari-focused Helm pack for **data engineering** workloads with:

- Apache Airflow for orchestration
- OpenLineage emission from Airflow
- Marquez API + UI for lineage storage and exploration
- NebariApp resources for Keycloak-backed auth at the gateway
- GitOps-first DAG delivery via Airflow `dags.gitSync`

## Why this pack

This pack is intended as a practical scaffold for Nebari deployments that need:

- Pipeline orchestration with auditability
- Lineage visibility for compliance and incident analysis
- Easy GitOps wiring for DAG repositories
- A path to extend into additional tools (for example Argo Workflows, OpenMetadata)

## Quick start

```bash
helm dependency update

helm install data-eng . \
  --namespace data-eng \
  --create-namespace \
  --set global.nebari.baseDomain=your-nebari-base-domain.example.com \
  --set airflow.defaultAirflowTag=3.2.1 \
  --set airflow.dags.gitSync.enabled=true \
  --set airflow.dags.gitSync.repo=https://github.com/YOUR-ORG/YOUR-AIRFLOW-DAGS.git \
  --set airflow.dags.gitSync.branch=main \
  --set airflow.dags.gitSync.subPath=dags
```

By default this resolves hostnames to:

- `airflow.<global.nebari.baseDomain>`
- `lineage.<global.nebari.baseDomain>`

You can still override either hostname explicitly with:

- `nebariapp.airflow.hostname`
- `nebariapp.marquez.hostname`

## Nebari profile values

Use the included opinionated Nebari profile:

```bash
helm upgrade --install data-eng . \
  --namespace data-eng \
  --create-namespace \
  -f values-nebari.yaml
```

Then set `global.nebari.baseDomain` and DAG repo details for your environment.

Note: the chart intentionally has no default `global.nebari.baseDomain`; install
will fail fast until you set it, to avoid misleading landing links.

## Hardened profile (generic)

For a reusable production-oriented baseline, layer `values-hardened.yaml`:

```bash
helm upgrade --install data-eng . \
  --namespace data-eng \
  --create-namespace \
  -f values-nebari.yaml \
  -f values-hardened.yaml
```

This profile adds:

- predictable Airflow resources for core components
- non-hook migration/user jobs (GitOps-friendly)
- persistent Airflow logs for auditability
- baseline Marquez API/Web resources + larger PostgreSQL storage
- Marquez PostgreSQL deployed as a StatefulSet
- Marquez API/Web PodDisruptionBudgets enabled

Important: for in-cluster Marquez Postgres mode, set strong values for:

- `marquez.postgresql.auth.password`
- `marquez.postgresql.auth.postgresPassword`

## ArgoCD GitOps example

An example ArgoCD `Application` is included at:

- `examples/argocd/application.yaml`

Apply it with:

```bash
kubectl apply -f examples/argocd/application.yaml
```

Edit `repoURL`, `global.nebari.baseDomain`, and DAG git-sync values before applying.

## GitSync-first defaults

Git sync is configured but disabled by default in `values.yaml`:

- `airflow.dags.gitSync.enabled=false`
- `airflow.dags.gitSync.repo`
- `airflow.dags.gitSync.branch`
- `airflow.dags.gitSync.subPath`

Enable it by setting:

- `airflow.dags.gitSync.enabled=true`
- `airflow.dags.gitSync.repo=<your-dag-repo>`

For private DAG repos, set:

- `airflow.dags.gitSync.credentialsSecret` for HTTPS username/password
- `airflow.dags.gitSync.sshKeySecret` for SSH key access
- convention: create a secret in the same namespace and set one of those values
  to its name (for example `airflow-git-https-secret`)

`PYTHONPATH` is intentionally not set by default. If your DAG repository relies on
custom local modules, configure `airflow.extraEnv` explicitly for your environment.

This pack uses Airflow Helm chart patterns for both pip-based dependency installs
and DAG Git sync:

- pip requirements via `_PIP_ADDITIONAL_REQUIREMENTS`:
  https://airflow.apache.org/docs/helm-chart/stable/production-guide.html#installing-additional-requirements
- GitSync DAG delivery:
  https://airflow.apache.org/docs/helm-chart/stable/manage-dag-files.html#using-git-sync

## Keycloak integration

The pack uses NebariApp auth blocks for gateway-level Keycloak integration on both endpoints:

- `nebariapp.airflow.auth`
- `nebariapp.marquez.auth`

Defaults:

- `provider: keycloak`
- `provisionClient: true`
- `redirectURI: /oauth2/callback`

Airflow app-level auth is also wired for Keycloak SSO (FAB OAuth) when the
pack is configured with a dedicated Airflow web OIDC client secret.
This enables role-based authorization inside Airflow using Keycloak groups.

Enable it with:

```yaml
airflow:
  keycloakWebSSO:
    enabled: true
    oidcClientSecretName: your-airflow-web-oidc-secret
    defaultRole: Viewer
```

The secret must contain:

- `client-id`
- `client-secret`
- `issuer-url`

Important: this must be a Keycloak client whose redirect URI includes
`https://<airflow-host>/auth/oauth-authorized/keycloak`.

## OpenLineage (General)

OpenLineage is treated in this pack as a lineage **standard interface** for the
platform, independent of any specific service implementation.

This keeps the lineage contract stable while allowing different emitters and
different lineage backends to be swapped in over time.

Extension direction:

- add more OpenLineage-enabled emitters (for example Spark/dbt jobs)
- route events to alternate or additional lineage backends
- keep governance/audit workflows centered on OpenLineage metadata semantics

## OpenLineage Wiring

Current wiring in this pack provides:

- default OpenLineage emission enabled
- a first-class lineage namespace value
- configurable transport destination settings

```mermaid
flowchart LR
  A[Pipeline Runtime / Emitter] -->|OpenLineage Events| B[OpenLineage Transport]
  B --> C[Lineage Backend]
  C --> D[Lineage UI / API]
  C --> E[Audit and Governance Workflows]
```

## Provider Profiles

Optional pip dependency bundles are available:

- `airflow.pipPackages.enabledProfiles`
- built-in profiles: `trino-iceberg`, `azure-blob`, `pandas`

Example:

```yaml
airflow:
  pipPackages:
    enabledProfiles:
      - trino-iceberg
      - azure-blob
```

## Connection Bootstrap

You can bootstrap Airflow connections via secret-backed `AIRFLOW_CONN_*` env vars:

- enable with `airflow.connections.enabled=true`
- create from values with `airflow.connections.createSecret=true`
- or reuse `airflow.connections.existingSecretName`

Example:

```yaml
airflow:
  connections:
    enabled: true
    createSecret: true
    entries:
      trino_default: trino://user:pass@trino-coordinator.trino:8080/iceberg
      azure_blob_connection: wasbs://account:key@container
```

## Network Policies

Optional ingress `NetworkPolicy` resources are included for:

- Airflow API server
- Marquez API
- Marquez Web
- Marquez PostgreSQL

Enable with:

- `networkPolicy.enabled=true`
- `networkPolicy.allowedNamespaces=[...]` for cross-namespace access

## External Marquez Database

By default, this pack deploys an in-cluster PostgreSQL for Marquez. You can
optionally switch Marquez to a managed/external Postgres:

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

When using in-cluster Marquez Postgres (`marquez.externalDatabase.enabled=false`),
you must explicitly set:

- `marquez.postgresql.auth.password`
- `marquez.postgresql.auth.postgresPassword`

If you prefer chart-managed secret creation instead of `existingSecretName`:

```yaml
marquez:
  externalDatabase:
    enabled: true
    createSecret: true
    passwordSecretKey: password
    password: "<db-password>"
```

## Managed Postgres for Airflow + Marquez

You can run both components against managed/external Postgres databases.

Example values:

```yaml
airflow:
  postgresql:
    enabled: false
  data:
    metadataSecretName: airflow-metadata-db
    resultBackendSecretName: airflow-result-backend-db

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

Secret examples:

```yaml
apiVersion: v1
kind: Secret
metadata:
  name: airflow-metadata-db
type: Opaque
stringData:
  connection: postgresql+psycopg2://airflow:<password>@postgres.example.com:5432/airflow
---
apiVersion: v1
kind: Secret
metadata:
  name: airflow-result-backend-db
type: Opaque
stringData:
  connection: db+postgresql://airflow:<password>@postgres.example.com:5432/airflow
---
apiVersion: v1
kind: Secret
metadata:
  name: marquez-external-db
type: Opaque
stringData:
  password: "<db-password>"
```

## Main files

- `Chart.yaml` - chart metadata + Airflow dependency
- `values.yaml` - NebariApp + Airflow + Marquez defaults
- `templates/` - Marquez stack and NebariApp resources

## Notes

- This repo still contains the original software-pack template examples under `examples/`.
- `openmetadata` is included as a placeholder values section (`openmetadata.enabled=false`) for future extension.
