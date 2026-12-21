---
title: Deployment Profiles
description: "Demo, hardened, production, and Argo CD install profiles for the pack."
---

## Nebari Demo

```bash
helm upgrade --install data-eng . \
  --namespace data-engineering \
  -f values-nebari.yaml \
  --set global.nebari.baseDomain=<nebari-base-domain> \
  --set marquez.postgresql.auth.password=<marquez-password>
```

For existing Marquez database credentials, replace password flag with
`marquez.postgresql.auth.existingSecret`. Supply Secret keys `password` and
`postgres-password`.

### Storage

| Volume claim | Requested | Pack retention policy |
| --- | ---: | --- |
| Airflow PostgreSQL | 8 GiB | Unset |
| Marquez PostgreSQL | 2 GiB | Cleanup disabled by default |
| Redis | 1 GiB | Unset |
| Airflow worker logs | 2 GiB | 7 days |
| Airflow triggerer logs | 1 GiB | 7 days |
| **Total (one replica each)** | **14 GiB** | |

### Upgrades

Kubernetes rejects upgrades that change StatefulSet claim sizes. Existing
installs that use `values-nebari.yaml`, including the Argo CD example, must set
their current sizes in `airflow.workers.celery.persistence.size`,
`airflow.triggerer.persistence.size` and
`marquez.postgresql.primary.persistence.size`. Earlier defaults were 100Gi,
100Gi and 20Gi. With Argo CD, set them in the Application's `helm.values`.

Configure [GitSync](/airflow/#dag-delivery), [connection injection](/airflow/#connections)
and [package bundles](/airflow/#runtime-packages) explicitly as needed.

## Hardened Baseline

`values-hardened.yaml` sets resource requests and limits. On clusters that
enforce NetworkPolicies, it restricts access to Airflow API, Marquez Web,
Marquez API, both bundled PostgreSQL databases and Redis.

Set [`networkPolicy.allowedNamespaces`](/configuration/#networkpolicy) to match
Envoy Gateway and Launchpad namespaces. All pods in listed namespaces can
reach Airflow and Marquez HTTP ports.

```bash
helm upgrade --install data-eng . \
  --namespace data-engineering \
  -f values-nebari.yaml \
  -f values-hardened.yaml \
  --set global.nebari.baseDomain=<nebari-base-domain> \
  --set marquez.postgresql.auth.password=<marquez-password>
```

## Production

Start with `values-production.yaml`. It pins official Airflow and Marquez
images by digest, requires external state and enables production validation.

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
Airflow API server, scheduler, DAG processor, triggerer, workers and any
chart managed DAG and log claims sync in wave `1`, after migration succeeds.
Optional user creation runs in wave `2`,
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

Operations already stuck under previous wave ordering may require
`argocd app terminate-op <app>` before synchronization can resume.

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
in configured repository. Helper enables local user creation. Set
`KEEP_ARGOCD_APP=true` to retain validation resources.
