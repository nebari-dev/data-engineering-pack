---
title: Deployment Profiles
description: "Demo, hardened, production, and Argo CD install profiles for the pack."
---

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

Load `values-argocd.yaml` after selected deployment profiles.
Deterministic rendering also requires stable Secret references through
`values-gitops.yaml`, `values-production.yaml` or deployment values, as the
[ArgoCD example](https://github.com/nebari-dev/data-engineering-pack/blob/main/examples/argocd/README.md) does. Without them, each new
revision replaces the Airflow Fernet key, Redis password and other signing
Secrets with new random values. Before
synchronization, provision Secrets referenced by selected configuration through
External Secrets, Sealed Secrets, SOPS or cluster secret manager.

Migration Job runs as `Sync` hook in wave `0`, alongside database resources.
Airflow API server, scheduler, DAG processor, triggerer and workers sync in
wave `1`, after migration succeeds. Optional user creation runs in wave `2`,
after workload readiness. Nebari SSO profile disables user creation. Both Jobs disable Helm hooks,
Kubernetes TTL cleanup and shared environment injection.
`BeforeHookCreation` deletes existing Job before creating its replacement.
`HookSucceeded` deletes successful Jobs. Failed Jobs remain available for
inspection until retry.

Bootstrap Jobs omit `airflow.env`, `airflow.secret`, `airflow.extraEnv` and
`airflow.extraEnvFrom`. Move required custom database settings into
`airflow.migrateDatabaseJob.env` and `airflow.createUserJob.env` before loading
`values-argocd.yaml`. Standard database and signing Secret references remain
available. Use images containing required providers. Runtime pip installation
through shared environment settings does not run inside bootstrap Jobs.

After synchronization, verify successful Argo operation, matching `Synced`
source revision and `Healthy` workloads. Confirm readiness after hook deletion
and later reconciliation. Back up metadata before migrations. Job recreation
provides no database rollback. Plain Helm deployments use selected profiles
directly.

Synchronize whole Application using hook strategy. Selecting individual
resources or using `--strategy apply` skips migration and user creation hooks.

Failed migration fails wave `0`. Argo retries the operation according to its
retry policy, then reports `Failed`. Airflow workloads keep their previous
version, because wave `1` never starts. Push corrected configuration and Argo
synchronizes it. Operations started before this ordering, when workloads shared
wave `0`, can stay `Running`: terminate them with `argocd app terminate-op`.
Argo CD `controller.sync.timeout.seconds` adds a platform-wide sync timeout.

For Application configuration and installation commands, see
[ArgoCD example instructions](https://github.com/nebari-dev/data-engineering-pack/blob/main/examples/argocd/README.md).

For production ArgoCD, load `values-production.yaml` then `values-argocd.yaml`.
Configure domain, database endpoints and existing Secret references before sync.

For a local ArgoCD smoke test against a Nebari/NIC cluster, use:

```bash
NEBARI_BASE_DOMAIN=<nebari-base-domain> \
./scripts/validate-local-argocd.sh
```

`TARGET_REVISION` defaults to `HEAD` and must resolve locally to commit available
in configured repository. Helper enables local user creation, subject to
migration failure limitation. Set `KEEP_ARGOCD_APP=true` to retain validation
resources.
