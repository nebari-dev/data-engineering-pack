# Deployment Profiles

This chart is meant to support a few deployment shapes without changing the
core install workflow.

## Nebari Demo

Use `values-nebari.yaml` for a Nebari-friendly demo baseline:

```bash
helm upgrade --install data-eng . \
  --namespace data-engineering \
  -f values-nebari.yaml \
  --set global.nebari.baseDomain=<nebari-base-domain> \
  --set airflow.dags.gitSync.enabled=false \
  --set airflow.connections.enabled=false \
  --set marquez.postgresql.auth.password=<marquez-password>
```

This command configures Nebari-native Airflow SSO and in-cluster Marquez
PostgreSQL. It disables the profile's demo DAG GitSync and connection bootstrap;
enable them with your own repository and secrets when needed. For PostgreSQL,
`marquez.postgresql.auth.existingSecret` can replace the inline password. The
Secret must contain `password` and `postgres-password`.

## Hardened Baseline

Layer `values-hardened.yaml` for a production-oriented baseline that is still
usable on generic Kubernetes storage:

```bash
helm upgrade --install data-eng . \
  --namespace data-engineering \
  -f values-nebari.yaml \
  -f values-hardened.yaml \
  --set global.nebari.baseDomain=<nebari-base-domain> \
  --set airflow.dags.gitSync.enabled=false \
  --set airflow.connections.enabled=false \
  --set marquez.postgresql.auth.password=<marquez-password>
```

This profile adds predictable resources, GitOps-friendly Airflow jobs, and
Marquez API/Web resource settings.

## Production

Use `values-production.yaml` or `values-reference-production.yaml` as a
renderable production baseline. These profiles set `global.production=true`,
use official Airflow and Marquez images pinned by digest, externalize runtime
state, and fail fast when unsafe demo defaults are reintroduced.

```bash
helm upgrade --install data-eng . \
  --namespace data-engineering \
  -f values-production.yaml \
  --set global.nebari.baseDomain=<nebari-base-domain> \
  --set marquez.marquez.db.host=<marquez-postgres-host> \
  --set marquez.marquez.existingSecretName=data-eng-marquez-db
```

The production profile assumes:

- official `apache/airflow` image pinned by digest, or an equivalent derivative
  image pinned by digest when your DAGs need additional providers
- externally managed Airflow database, result backend, and broker secrets
- externally managed Marquez PostgreSQL
- stable Fernet/API/JWT secrets for Airflow
- Airflow app-native Keycloak SSO enabled
- backup and restore procedures exist for the external databases and secrets
  before production upgrades are attempted

Production-mode validation rejects:

- placeholder domains such as `nebari.example.com`
- placeholder Airflow image repositories such as `ghcr.io/your-org/...`
- missing Airflow or Marquez image digests
- runtime Airflow pip installs
- Airflow chart-managed PostgreSQL or Redis
- missing Airflow Fernet/API/JWT/database/broker secret names
- Marquez in-cluster PostgreSQL
- missing Marquez external database secret
- Marquez startup migrations
- disabled NetworkPolicies or broad same-namespace ingress

The production profile enables NetworkPolicies with
`networkPolicy.allowedNamespaces=["envoy-gateway-system", "nebari-system"]`.
Adjust that list if your Nebari gateway or Launchpad health checker runs in a
different namespace.

Production backups are intentionally not implemented by this chart. Airflow
metadata, Marquez lineage metadata, result backend state, and durable secrets
live outside the release in production and should be protected by the managed
database and secret-management systems that own them. The local backup helper is
only for demo profiles that use chart-managed PostgreSQL.

## ArgoCD / GitOps

Use `examples/argocd/application.yaml` for ArgoCD. Load `values-argocd.yaml` after
selected deployment profiles. Deterministic rendering also requires stable
Secret references through `values-gitops.yaml`, `values-production.yaml` or
deployment values. Provision referenced Secrets through External Secrets,
Sealed Secrets, SOPS or cluster secret manager before synchronization.

Argo overlay changes bootstrap Job lifecycle independently from database and
credential choices. Migration uses `Sync` wave `0` alongside database resources.
Optional user creation uses wave `1` after migration and workload readiness.
Both Jobs disable Helm hooks, TTL cleanup and custom environment injection.
`BeforeHookCreation,HookSucceeded` recreates Jobs before synchronization and
removes successful hooks. Failed hooks retain diagnostics until retry.

Bootstrap Jobs omit `airflow.env`, `airflow.secret`, `airflow.extraEnv` and
`airflow.extraEnvFrom`. Move required custom database settings into
`airflow.migrateDatabaseJob.env` and `airflow.createUserJob.env` before adopting
Argo overlay. Standard database and signing Secret references remain available.
Use images containing required providers. Runtime pip installation through
shared environment settings does not run inside bootstrap Jobs.

Wait for completed operation, `Synced` revision and `Healthy` workloads after
each synchronization. Verify readiness after hook deletion and subsequent
reconciliation. Back up metadata before migrations. Hook recreation provides
no database rollback. Plain Helm deployments use selected profiles directly.
Use full hook synchronization. Resource selected sync and apply strategy skip hooks.

The ArgoCD example:

- fixes `releaseName` to `data-eng`
- labels the namespace with `nebari.dev/managed=true`
- enables `ServerSideApply=true`

The example renders the chart from the pack's Git repository. Set
`global.nebari.baseDomain` and provision the referenced database Secret before
applying. DAG GitSync and connection bootstrap are disabled by default; configure
them with your own repository and secrets when needed. See the
[ArgoCD example instructions](https://github.com/nebari-dev/data-engineering-pack/blob/main/examples/argocd/README.md).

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

For production ArgoCD, load `values-production.yaml` then `values-argocd.yaml`.
Configure domain, database endpoints and existing Secret references before sync.

For a local ArgoCD smoke test against a Nebari/NIC cluster, use:

```bash
NEBARI_BASE_DOMAIN=<nebari-base-domain> \
./scripts/validate-local-argocd.sh
```

Helper resolves `TARGET_REVISION` locally, defaulting to `HEAD`, and requests
full hook synchronization. Commit must exist in configured repository. Validation
requires matching completed operation, `Synced` commit and `Healthy` workloads.
Browser/OpenLineage checks follow. `KEEP_ARGOCD_APP=true` skips cleanup.
