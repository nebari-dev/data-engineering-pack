---
title: Deployment Profiles
description: "Demo, hardened, production, and Argo CD install profiles for the pack."
---

## Nebari Demo

Follow [Quickstart](/quickstart/) to install `values-nebari.yaml` without
demo GitSync or connection Secrets. For existing Marquez credentials,
drop password flag and set `marquez.postgresql.auth.existingSecret` to
your Secret name. See [required keys](/lineage/#marquez).

## Hardened Baseline

Add `-f values-hardened.yaml` after `-f values-nebari.yaml` in Quickstart.
Keep domain override. This profile sets resource requests and limits for
Airflow and Marquez and leaves shared log storage disabled.

## Production

Start from `values-production.yaml` or `values-reference-production.yaml`.
Both enable Airflow SSO, pin images by digest and disable bundled databases
and Redis. Replace sample endpoints and Secret references before deployment.

- Provision Airflow metadata PostgreSQL, Celery broker and result backend.
  Create connection Secrets and stable Fernet, API and JWT Secrets.
- Supply [managed Marquez PostgreSQL credentials](/lineage/#marquez).
  Run migrations separately before starting Marquez.
- Include gateway and Launchpad health check namespaces in
  `networkPolicy.allowedNamespaces`.
- Configure [remote task logs](/airflow/#remote-logs) for durable log access.

```bash
helm upgrade --install data-eng . \
  --namespace data-engineering \
  -f values-production.yaml \
  --set-string global.nebari.baseDomain="${NEBARI_BASE_DOMAIN:?}" \
  --set-string marquez.marquez.db.host="${MARQUEZ_POSTGRES_HOST:?}" \
  --set-string marquez.marquez.existingSecretName="${MARQUEZ_DB_SECRET:?}"
```

See [Backup and Restore](/operations/#backup-and-restore) and
[Migration Validation](/operations/#migration-validation) before upgrades.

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

Use `scripts/validate-local-argocd.sh` only on disposable Nebari clusters
with Argo CD. Helper creates test credentials. Cleanup deletes Argo CD
Application and entire target namespace unless `KEEP_ARGOCD_APP=true`.

- Set [browser credentials](/operations/#browser-validation) and `NEBARI_BASE_DOMAIN`.
- Configure DNS and TLS for `airflow-argocd.<baseDomain>`,
  `lineage-argocd.<baseDomain>` and `api.lineage-argocd.<baseDomain>`.
- Before each fresh run, create target namespace (`NAMESPACE`, default
  `data-engineering-argocd`) and provision `airflow-git-https-secret` and
  `airflow-demo-connections` there. Sample Application disables GitSync and
  connection injection.

`TARGET_REVISION` defaults to `HEAD` and must resolve locally to commit available
in configured repository. Helper enables local user creation.
