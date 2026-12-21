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
