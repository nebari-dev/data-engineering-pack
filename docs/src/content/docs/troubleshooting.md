---
title: Troubleshooting
description: "Real failure modes with symptoms and fixes."
---

## Namespace Is Not Managed By Nebari

Apply required label to opt in.

```bash
kubectl label namespace data-engineering nebari.dev/managed=true --overwrite
```

## NebariApp Is Not Ready

Inspect conditions for all three Quickstart routes.

```bash
kubectl -n data-engineering get nebariapp -l app.kubernetes.io/instance=data-eng -o yaml
```

Check backend Service names and ports, namespace label, gateway, TLS,
Keycloak client and group resolution. NebariApp readiness alone does
not establish workload health. Check pods separately for database errors.

## Browser Validation Credentials

Use [browser validation](/operations/#browser-validation) credentials.
For Airflow access errors, check [group membership](/airflow/#roles-and-groups)
and sign in again after role changes.

## Airflow Login Loop

Nebari profile delegates login to Airflow. Check that Airflow client
registers `https://<airflow-host>/auth/oauth-authorized/keycloak`.
If gateway login is also enabled, verify each flow uses its
[own client and callback](/airflow/#client-credentials).

## GitSync Failures

With GitSync enabled, check DAG processor, worker and triggerer pods.

```bash
kubectl -n data-engineering logs deploy/data-eng-dag-processor -c git-sync
kubectl -n data-engineering describe pod -l release=data-eng,tier=airflow
```

Common causes:

- `airflow.dags.gitSync.enabled=true` without `repo`
- missing [HTTPS Secret keys](/airflow/#dag-delivery) or inherited demo credentials on public repositories
- SSH repo without `sshKeySecret`
- Configuring `sshKeySecret` without `knownHosts` fails Helm validation.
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

For bundled Marquez, check ingestion separately from DAG scheduling.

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

Check key names and sizes without printing credentials. Confirm
`client-id`, `client-secret` and `issuer-url` contain nonblank values.
After correction, API server retries on container restart. Restart
Deployment to skip Kubernetes backoff.

```bash
kubectl -n data-engineering describe secret data-eng-nebari-data-engineering-pack-airflow-oidc-client
kubectl -n data-engineering rollout restart deploy/data-eng-api-server
```

## Marquez Ignores A Config Change

Helm upgrades replace Marquez API pods when rendered `config.yml` changes.
After direct ConfigMap edits, restart Marquez and check rollout status.

```bash
kubectl -n data-engineering rollout restart deploy/data-eng-marquez
kubectl -n data-engineering rollout status deploy/data-eng-marquez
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
