# Troubleshooting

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
```

Common causes:

- Backend Service name or port does not exist
- Namespace is not labeled
- Gateway, TLS, or Keycloak dependencies are not healthy

## Airflow Login Loop

Gateway login and Airflow app-native login are separate. Browser validation may
need to complete both:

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
kubectl -n data-engineering logs deploy/data-eng-nebari-data-engineering-pack-marquez
```

For production change windows, set `marquez.api.migrateOnStartup=false`, back up
the database, run migrations as a controlled release step, then roll the API.

## No Lineage Events Visible

Check:

- Airflow image contains `apache-airflow-providers-openlineage`
- `airflow.openlineage.transport.url` is the Marquez API base URL only
- `airflow.openlineage.transport.endpoint` is `api/v1/lineage`
- The Airflow task actually emits OpenLineage events
- Marquez API is reachable from Airflow pods

Use the bundled smoke emitter to isolate Marquez/API connectivity from Airflow
DAG scheduling:

```bash
./scripts/emit-openlineage-smoke.sh
```

## ArgoCD OutOfSync From Random Secrets

Use `values-gitops.yaml` or `values-production.yaml` and reference existing
secrets for Airflow Fernet/API/JWT/database/broker values. Do not let Helm
generate random secrets in GitOps production profiles.
