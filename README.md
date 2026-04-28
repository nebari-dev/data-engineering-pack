# nebari-data-engineering-pack

A Nebari-focused Helm pack for data engineering workloads:

- Apache Airflow for workflow orchestration
- OpenLineage emission from Airflow
- Marquez API and Web UI for lineage storage and exploration
- NebariApp resources for Nebari gateway routing, TLS, Launchpad metadata, and Keycloak auth
- GitSync-first DAG delivery for GitOps-style Airflow deployments

## What Gets Deployed

With release name `data-eng`, the chart deploys the following stack.

### Airflow

Airflow is deployed through the upstream Apache Airflow Helm chart dependency.
The local/demo profile includes:

- API/UI Service and Deployment, usually `data-eng-api-server`
- Scheduler, DAG processor, triggerer, workers, and Redis
- Airflow metadata PostgreSQL unless disabled by production values
- Migration and optional create-user jobs
- ConfigMaps, Secrets, ServiceAccounts, RBAC, and optional PVCs from the Airflow chart

Production installs should use `values-production.yaml` to disable in-chart
Airflow PostgreSQL, reference external database/broker secrets, and use a
prebuilt Airflow image instead of runtime pip installs.

### OpenLineage

Airflow is configured to emit OpenLineage events with:

- `airflow.openlineage.namespace`
- `airflow.openlineage.transport.url`
- `airflow.openlineage.transport.endpoint`

By default, the transport URL points to the in-cluster Marquez API Service and
the endpoint is `api/v1/lineage`. The chart fails rendering if the endpoint is
accidentally included in both values.

### Marquez

The chart deploys:

- Marquez API Deployment and Service
- Marquez Web Deployment and Service
- Marquez ConfigMap
- Marquez database Secret or external database Secret reference
- Optional in-cluster PostgreSQL StatefulSet and headless Service
- ServiceAccounts for API, Web, and in-cluster PostgreSQL
- Optional PodDisruptionBudgets and NetworkPolicies

Production installs should use managed PostgreSQL through
`marquez.externalDatabase` and set `marquez.postgresql.enabled=false`.

### NebariApps

When `nebariapp.enabled=true`, the chart creates two NebariApp resources:

- `data-eng-nebari-data-engineering-pack-airflow`
- `data-eng-nebari-data-engineering-pack-marquez`

Default hostnames are derived from `global.nebari.baseDomain`:

- `https://airflow.<global.nebari.baseDomain>/`
- `https://lineage.<global.nebari.baseDomain>/`

You can override either hostname with:

- `nebariapp.airflow.hostname`
- `nebariapp.marquez.hostname`

The target namespace must be labeled `nebari.dev/managed=true` for
nebari-operator to reconcile routing, TLS, auth, and Launchpad status.

## Quick Start

Prerequisites:

- A Nebari/NIC cluster with nebari-operator, Envoy Gateway, cert-manager, and Keycloak
- Helm and kubectl configured for the target cluster
- A namespace labeled for Nebari management
- A strong Marquez PostgreSQL password when using the default in-cluster Marquez database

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

Expected URLs:

- `https://airflow.<nebari-base-domain>/`
- `https://lineage.<nebari-base-domain>/`

`global.nebari.baseDomain` intentionally has no default. The chart fails fast
without it so rendered NebariApp hostnames are never misleading.

## Install Profiles

### Nebari Demo

Use `values-nebari.yaml` for a Nebari-friendly demo baseline:

```bash
helm upgrade --install data-eng . \
  --namespace data-engineering \
  -f values-nebari.yaml \
  --set global.nebari.baseDomain=<nebari-base-domain> \
  --set marquez.postgresql.auth.password=<marquez-password>
```

This keeps Airflow DAG GitSync disabled until you provide a repository and uses
in-cluster Marquez PostgreSQL by default.

### Hardened Baseline

Layer `values-hardened.yaml` for a production-oriented baseline that is still
usable on generic Kubernetes storage:

```bash
helm upgrade --install data-eng . \
  --namespace data-engineering \
  -f values-nebari.yaml \
  -f values-hardened.yaml \
  --set global.nebari.baseDomain=<nebari-base-domain> \
  --set marquez.postgresql.auth.password=<marquez-password>
```

This profile adds predictable Airflow resources, GitOps-friendly Airflow jobs,
Marquez API/Web resources, a Marquez PostgreSQL StatefulSet, and Marquez
PodDisruptionBudgets.

### Production

Layer `values-production.yaml` after `values-nebari.yaml` and replace the
placeholder image and secret names before installing:

```bash
helm upgrade --install data-eng . \
  --namespace data-engineering \
  -f values-nebari.yaml \
  -f values-production.yaml
```

Production Airflow should use a prebuilt image with OpenLineage and provider
packages already installed, for example:

```text
ghcr.io/your-org/airflow-data-engineering:3.2.1-openlineage
```

That profile disables runtime pip installs, disables in-chart Airflow
PostgreSQL, references stable Airflow Fernet/API/JWT/database/broker secrets,
disables default admin creation, and enables Airflow app-native Keycloak SSO.

### ArgoCD / GitOps

Use `examples/argocd/application.yaml` as the starting point. For deterministic
rendering, layer `values-gitops.yaml` or `values-production.yaml` and create the
referenced secrets out-of-band with External Secrets, Sealed Secrets, SOPS, or
your cluster secret manager.

The ArgoCD example:

- fixes `releaseName` to `data-eng`
- labels the namespace with `nebari.dev/managed=true`
- enables `ServerSideApply=true`

Edit `repoURL`, `global.nebari.baseDomain`, DAG GitSync values, and secret names
before applying:

```bash
kubectl apply -f examples/argocd/application.yaml
```

Common GitOps/production secrets:

- `data-eng-airflow-fernet-key`
- `data-eng-airflow-api-secret-key`
- `data-eng-airflow-jwt-secret`
- `data-eng-airflow-metadata`
- `data-eng-airflow-result-backend`
- `data-eng-airflow-broker-url`
- `data-eng-airflow-redis`
- `data-eng-marquez-db`

Do not rely on Helm-generated random secrets for GitOps production installs.

## DAG Delivery

GitSync is configured but disabled by default:

- `airflow.dags.gitSync.enabled=false`
- `airflow.dags.gitSync.repo`
- `airflow.dags.gitSync.branch`
- `airflow.dags.gitSync.subPath`

Enable it with:

```yaml
airflow:
  dags:
    gitSync:
      enabled: true
      repo: https://github.com/YOUR-ORG/YOUR-AIRFLOW-DAGS.git
      branch: main
      subPath: dags
```

For private HTTPS repos:

```yaml
apiVersion: v1
kind: Secret
metadata:
  name: airflow-git-https-secret
type: Opaque
stringData:
  GITSYNC_USERNAME: <username>
  GITSYNC_PASSWORD: <token>
```

```yaml
airflow:
  dags:
    gitSync:
      enabled: true
      repo: https://github.com/YOUR-ORG/YOUR-AIRFLOW-DAGS.git
      credentialsSecret: airflow-git-https-secret
```

For private SSH repos:

```yaml
apiVersion: v1
kind: Secret
metadata:
  name: airflow-git-ssh-secret
type: Opaque
stringData:
  gitSshKey: |
    -----BEGIN OPENSSH PRIVATE KEY-----
    ...
    -----END OPENSSH PRIVATE KEY-----
```

```yaml
airflow:
  dags:
    gitSync:
      enabled: true
      repo: git@github.com:YOUR-ORG/YOUR-AIRFLOW-DAGS.git
      sshKeySecret: airflow-git-ssh-secret
      knownHosts: |
        github.com ssh-ed25519 <host-key>
```

`PYTHONPATH` is intentionally not set by default. If your DAG repository relies
on custom local modules, configure `airflow.extraEnv` explicitly.

## Airflow Configuration

### Runtime Packages

Runtime pip installs are useful for demos and local exploration only. Production
installs should set `airflow.pipPackages.installAtRuntime=false` and build a
custom image.

Optional dependency profiles are available:

- `trino-iceberg`
- `azure-blob`
- `pandas`

Example:

```yaml
airflow:
  pipPackages:
    enabledProfiles:
      - trino-iceberg
      - azure-blob
```

### Connections

Airflow connections can be bootstrapped from `AIRFLOW_CONN_*` environment
variables through a Secret:

```yaml
airflow:
  connections:
    enabled: true
    createSecret: true
    entries:
      trino_default: trino://user:pass@trino-coordinator.trino:8080/iceberg
      azure_blob_connection: wasbs://account:key@container
```

For production, prefer `airflow.connections.existingSecretName`.

### Remote Logs

Production installs should use remote task logs rather than local log PVCs:

```yaml
airflow:
  config:
    logging:
      remote_logging: "True"
      remote_base_log_folder: s3://your-airflow-logs/prefix
      remote_log_conn_id: aws_default
```

Provide the referenced Airflow connection through `airflow.connections` or an
existing secret.

### Metrics

Metrics are enabled through the upstream chart's StatsD exporter. Keep
`airflow.statsd.enabled=true`, scrape the StatsD service, and alert on scheduler
heartbeat, failed DAG runs, queued/running task saturation, and metadata database
connectivity.

## OpenLineage And Marquez

OpenLineage is the lineage contract for this pack. Airflow emits events and
Marquez stores and visualizes them.

For a quick lineage smoke test after install:

```bash
./scripts/emit-openlineage-smoke.sh
```

Then validate that the browser UI includes the emitted job:

```bash
EXPECT_MARQUEZ_TEXT=nebari_pack_smoke \
NEBARI_BASE_DOMAIN=<nebari-base-domain> \
./scripts/validate-nebari-browser.cjs
```

For a DAG-based test, copy
`examples/airflow-dags/openlineage_smoke.py` into your configured DAG repository
and trigger `openlineage_smoke` in Airflow.

## Marquez Database

By default, this pack deploys in-cluster PostgreSQL for Marquez. This is suitable
for demos, local installs, and small-team evaluation. Production installs should
use a managed/external PostgreSQL database:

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

When using the in-cluster database, explicitly set:

- `marquez.postgresql.auth.password`

Marquez migrations run at API startup by default through
`marquez.api.migrateOnStartup=true`. For production change windows, set it to
`false`, take a database backup, and run migrations as a controlled release step
before rolling the API deployment.

Retention can be enabled with `marquez.dbRetention.enabled=true` and tuned with:

- `marquez.dbRetention.frequencyMins`
- `marquez.dbRetention.numberOfRowsPerBatch`
- `marquez.dbRetention.retentionDays`

## NebariApp And Auth

The chart uses NebariApp resources for Airflow and Marquez. For each enabled app,
nebari-operator reconciles the backend route and, when auth is enabled, the
Keycloak/Envoy Gateway auth glue.

Important values:

- `nebariapp.enabled`
- `nebariapp.airflow.enabled`
- `nebariapp.airflow.hostname`
- `nebariapp.airflow.auth`
- `nebariapp.marquez.enabled`
- `nebariapp.marquez.hostname`
- `nebariapp.marquez.auth`

Defaults:

- `provider: keycloak`
- `provisionClient: true`
- `enforceAtGateway: true`
- `redirectURI: /oauth2/callback`
- scopes: `openid`, `profile`, `email`, `groups`

When `provisionClient=true`, nebari-operator creates a Keycloak client and a
Secret named `<nebariapp-name>-oidc-client` with:

- `client-id`
- `client-secret`
- `issuer-url` when available

When `enforceAtGateway=true`, Envoy Gateway enforces login before traffic reaches
the backend Service.

### Airflow Keycloak SSO

Gateway auth protects the Airflow route, but Airflow still needs app-native auth
for Airflow RBAC, API authorization, and user/session state. Enable Airflow's
FAB OAuth integration with:

```yaml
airflow:
  keycloakWebSSO:
    enabled: true
    oidcClientSecretName: data-eng-airflow-web-oidc-client
    defaultRole: Viewer
```

The secret must contain:

- `client-id`
- `client-secret`
- `issuer-url`

The Keycloak client redirect URI must include:

```text
https://<airflow-host>/auth/oauth-authorized/keycloak
```

### App-Native OAuth

Some applications need their own OAuth integration for RBAC. In those cases, use
the operator-created OIDC Secret as input to the app and decide whether gateway
enforcement should also stay enabled.

Gateway-only auth:

```yaml
auth:
  enabled: true
  provider: keycloak
  provisionClient: true
  enforceAtGateway: true
```

App-native auth without gateway enforcement:

```yaml
auth:
  enabled: true
  provider: keycloak
  provisionClient: true
  enforceAtGateway: false
```

Typical environment wiring:

```yaml
extraEnvRaw:
  - name: OAUTH_CLIENT_ID
    valueFrom:
      secretKeyRef:
        name: <nebariapp-name>-oidc-client
        key: client-id
  - name: OAUTH_CLIENT_SECRET
    valueFrom:
      secretKeyRef:
        name: <nebariapp-name>-oidc-client
        key: client-secret
  - name: OAUTH_ISSUER_URL
    valueFrom:
      secretKeyRef:
        name: <nebariapp-name>-oidc-client
        key: issuer-url
        optional: true
```

## Network Policies

Optional ingress `NetworkPolicy` resources are included for:

- Airflow API server
- Marquez API
- Marquez Web
- Marquez PostgreSQL

Enable with:

```yaml
networkPolicy:
  enabled: true
  allowedNamespaces:
    - data-engineering
```

## Troubleshooting

### Namespace Is Not Managed By Nebari

Symptom: NebariApps do not become Ready, or status mentions
`NamespaceNotOptedIn`.

Fix:

```bash
kubectl label namespace data-engineering nebari.dev/managed=true --overwrite
```

### NebariApp Is Not Ready

Check conditions:

```bash
kubectl -n data-engineering get nebariapp data-eng-nebari-data-engineering-pack-airflow -o yaml
kubectl -n data-engineering get nebariapp data-eng-nebari-data-engineering-pack-marquez -o yaml
```

Common causes:

- backend Service name or port does not exist
- namespace is not labeled
- Gateway, TLS, or Keycloak dependencies are not healthy
- referenced auth or database secrets are missing

### Airflow Login Loop

Gateway login and Airflow app-native login are separate. Browser validation may
need to complete both:

1. Nebari/Keycloak login for the route
2. Airflow `Sign In with keycloak` for Airflow RBAC

For production, enable `airflow.keycloakWebSSO.enabled=true` and use a Keycloak
client whose redirect URI includes:

```text
https://<airflow-host>/auth/oauth-authorized/keycloak
```

### GitSync Failures

Check the scheduler, worker, triggerer, and DAG processor pods:

```bash
kubectl -n data-engineering logs deploy/data-eng-scheduler -c git-sync
kubectl -n data-engineering describe pod -l release=data-eng,tier=airflow
```

Common causes:

- `airflow.dags.gitSync.enabled=true` without `repo`
- private HTTPS repo without `credentialsSecret`
- SSH repo without `sshKeySecret`
- SSH repo without `knownHosts`
- wrong `subPath`

### Marquez Migration Failures

Check the API pod:

```bash
kubectl -n data-engineering logs deploy/data-eng-nebari-data-engineering-pack-marquez
```

For production change windows, set `marquez.api.migrateOnStartup=false`, back up
the database, run migrations as a controlled release step, then roll the API.

### No Lineage Events Visible

Check:

- Airflow image contains `apache-airflow-providers-openlineage`
- `airflow.openlineage.transport.url` is the Marquez API base URL only
- `airflow.openlineage.transport.endpoint` is `api/v1/lineage`
- the Airflow task actually emits OpenLineage events
- Marquez API is reachable from Airflow pods

Use the bundled smoke emitter to isolate Marquez/API connectivity from Airflow
DAG scheduling:

```bash
./scripts/emit-openlineage-smoke.sh
```

### ArgoCD OutOfSync From Random Secrets

Use `values-gitops.yaml` or `values-production.yaml` and reference existing
secrets for Airflow Fernet/API/JWT/database/broker values.

## Main Files

- `Chart.yaml` - chart metadata and Airflow dependency
- `values.yaml` - default Airflow, Marquez, OpenLineage, and NebariApp values
- `values-nebari.yaml` - Nebari demo profile
- `values-hardened.yaml` - hardened generic baseline
- `values-gitops.yaml` - deterministic GitOps profile
- `values-production.yaml` - production-oriented external-service profile
- `templates/` - Marquez stack, NebariApp resources, secrets, policies, and helpers
- `examples/` - ArgoCD, sample Airflow DAGs, and software-pack examples
- `scripts/` - browser validation and OpenLineage smoke-test helpers

## Notes

- This repo still contains the original software-pack template examples under `examples/`.
- `openmetadata` is included as a placeholder values section (`openmetadata.enabled=false`) for future extension.
