---
title: Troubleshooting
description: "Real failure modes with symptoms and fixes."
---

## Namespace Is Not Managed By Nebari

Symptom: NebariApps do not become Ready, or status mentions
`NamespaceNotOptedIn`.

Fix:

```bash
kubectl label namespace data-engineering nebari.dev/managed=true --overwrite
```

## NebariApp Is Not Ready

Check conditions:

```bash
kubectl -n data-engineering get nebariapp data-eng-nebari-data-engineering-pack-airflow -o yaml
kubectl -n data-engineering get nebariapp data-eng-nebari-data-engineering-pack-marquez -o yaml
kubectl -n data-engineering get nebariapp data-eng-nebari-data-engineering-pack-marquez-api -o yaml
```

Common causes:

- backend Service name or port does not exist
- namespace is not labeled
- Gateway, TLS, or Keycloak dependencies are not healthy
- referenced auth or database secrets are missing
- the component is disabled but the matching NebariApp route is still enabled

## Browser Validation Credentials

`scripts/validate-nebari-browser.cjs` requires an ordinary test user's
`KEYCLOAK_USERNAME` and `KEYCLOAK_PASSWORD`. It does not read the realm-admin
secret by default; CI and shared validation runs should use an unprivileged user
that has access to Airflow and Marquez.

## Airflow Login Loop

Gateway login and Airflow app-native login are separate. The Nebari demo profile
intentionally sets `nebariapp.airflow.auth.enforceAtGateway=false` so Airflow
can use app-native Keycloak OAuth for its own RBAC instead of gateway OAuth plus
a second Airflow login. Browser validation may still need to complete both when
gateway enforcement is enabled in another profile:

1. Nebari/Keycloak login for the route
2. Airflow `Sign In with keycloak` for Airflow RBAC

For production, enable `airflow.keycloakWebSSO.enabled=true` and use a Keycloak
client whose redirect URI includes:

```text
https://<airflow-host>/auth/oauth-authorized/keycloak
```

## GitSync Failures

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

## Marquez Migration Failures

Check the API pod:

```bash
kubectl -n data-engineering logs deploy/data-eng-marquez
```

For production change windows, set `marquez.marquez.migrateOnStartup=false`,
back up the database, run migrations as a controlled release step, then roll the
API.

## No Lineage Events Visible

Check:

- Airflow image contains `apache-airflow-providers-openlineage`
- `airflow.openlineage.transport.url` is the lineage API base URL only
- `airflow.openlineage.transport.endpoint` is the expected lineage endpoint
- the Airflow task actually emits OpenLineage events
- the lineage backend is reachable from Airflow pods

Use the bundled smoke emitter to isolate backend/API connectivity from DAG
scheduling:

```bash
./scripts/emit-openlineage-smoke.sh
```

## Airflow API Server Fails To Start With SSO Enabled

Symptom: SSO is enabled and the API server pod restarts in a loop. Its log
shows `Airflow Keycloak SSO requires nonempty credentials` followed by the
missing setting names.

Cause: the API server started before the operator wrote the OIDC Secret, or the
Secret is missing a key or has a blank value. The API server refuses to start
instead of falling back to database login.

Fix: confirm the Secret has `client-id`, `client-secret`, and `issuer-url`. The
API server recovers on its next container restart. Restart it yourself to skip
the Kubernetes restart backoff:

```bash
kubectl -n data-engineering get secret data-eng-nebari-data-engineering-pack-airflow-oidc-client -o jsonpath='{.data}'
kubectl -n data-engineering rollout restart deploy/data-eng-api-server
```

## Marquez Ignores A Config Change

Symptom: you changed a Marquez setting, such as retention, and upgraded, but
Marquez still behaves the old way.

Cause: Marquez reads its config only at startup, and the Deployment does not
restart when its ConfigMap changes. Tracked in
[issue #30](https://github.com/nebari-dev/data-engineering-pack/issues/30).

Fix: restart Marquez after any config change:

```bash
kubectl -n data-engineering rollout restart deploy/data-eng-marquez
```

## Argo CD Regenerates Airflow Secrets

Without Secret names, the Airflow chart generates the Fernet key, API secret
key, JWT secret, Redis password and broker URL with random values. Argo CD
renders new values on every new revision. Symptoms after a sync:

- `cryptography.fernet.InvalidToken` when Airflow reads saved connections or
  variables.
- Celery workers fail with `invalid username-password pair` for Redis. Redis
  keeps its startup password, and restarted workers get the new one.
- Pods that start during the sync fail with
  `CreateContainerConfigError: secret "<release>-fernet-key" not found`.

Use `values-gitops.yaml` or `values-production.yaml`, or set the Secret names
as the [ArgoCD example](https://github.com/nebari-dev/data-engineering-pack/blob/main/examples/argocd/README.md) does, and reference
existing Secrets for Airflow Fernet/API/JWT/database/broker values. To move an
existing install, follow
[Upgrading From Generated Secrets](https://github.com/nebari-dev/data-engineering-pack/blob/main/examples/argocd/README.md#upgrading-from-generated-secrets).

## PostgreSQL Fails After Upgrade

Symptom: after an upgrade, `data-eng-postgresql-0` or
`data-eng-marquez-postgresql-0` crash loops with
`FATAL: database files are incompatible with server`.
Logs may also report missing `/bitnami/postgresql/data/postgresql.conf`.

Cause: bundled PostgreSQL is 17 and can't open data from earlier chart
versions (PostgreSQL 16 for Airflow, 14 for Marquez).

Fix: roll back, back up, recreate both volumes, and restore into the empty
databases before Airflow migrates them. If you haven't upgraded yet, skip the
first three commands. To start empty instead, skip the rollback, backup and
restore, and upgrade once without extra flags.

```bash
kubectl -n data-engineering delete job -l tier=airflow
helm rollback data-eng -n data-engineering
kubectl -n data-engineering delete pod data-eng-postgresql-0 data-eng-marquez-postgresql-0
export BACKUP_DIR=/tmp/pg17-backup
scripts/backup-local-databases.sh backup
kubectl -n data-engineering delete job -l tier=airflow
kubectl -n data-engineering scale statefulset data-eng-postgresql data-eng-marquez-postgresql --replicas=0
kubectl -n data-engineering delete pvc data-data-eng-postgresql-0 data-data-eng-marquez-postgresql-0
# Rerun your helm upgrade --install command with the new chart, without --wait, adding:
#   --set airflow.migrateDatabaseJob.enabled=false --set airflow.createUserJob.enabled=false
kubectl -n data-engineering wait --for=condition=Ready pod/data-eng-postgresql-0 pod/data-eng-marquez-postgresql-0 --timeout=5m
CONFIRM_RESTORE=true RESTORE_DIR="$BACKUP_DIR" scripts/backup-local-databases.sh restore
# Rerun your helm upgrade --install command without those two flags.
kubectl -n data-engineering rollout restart deploy/data-eng-marquez
```

With Argo CD, run the same steps with these changes:

- Disable automated sync before recovery. After restoring both databases,
  run a full manual sync in place of the second Helm upgrade. Re-enable
  automated sync.
- Roll back by syncing the previous revision with server-side apply. Without
  it, the old StatefulSets keep the new startup command.
- Replace the first upgrade with a sync of only the two PostgreSQL
  StatefulSets and their `-init-scripts` ConfigMaps. It skips the migration
  hook.
- Skip the `delete job` commands.
