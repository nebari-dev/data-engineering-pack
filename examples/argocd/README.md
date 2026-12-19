# ArgoCD Example

This folder contains a GitOps example for deploying `nebari-data-engineering-pack` as an ArgoCD `Application`.

## Files

- `application.yaml`: baseline ArgoCD Application with Nebari namespace metadata

## Usage

1. Register the pack's Git repository with ArgoCD. Supply repository credentials
   when required. The Application uses the `nebari-apps` AppProject, which NIC
   creates for packs. NIC locks down the `default` project, so Applications in it
   fail to sync.
2. Set `global.nebari.baseDomain` in the inline `spec.source.helm.values` block.
3. Create the `data-engineering` namespace and provision these Secrets there,
   using your secret manager. Keep their values stable across syncs.

   | Secret | Key | Value |
   |---|---|---|
   | `data-eng-marquez-postgresql` | `postgres-password`, `password` | Marquez database administrator and user passwords |
   | `data-eng-airflow-fernet-key` | `fernet-key` | Fernet key that encrypts Airflow connections and variables |
   | `data-eng-airflow-api-secret-key` | `api-secret-key` | random string that signs API server sessions |
   | `data-eng-airflow-jwt-secret` | `jwt-secret` | random string that signs Airflow task tokens |
   | `data-eng-airflow-redis` | `password` | Redis password |
   | `data-eng-airflow-broker-url` | `connection` | `redis://:<redis-password>@data-eng-redis:6379/0`, with the same password |

   For a test cluster without a secret manager:

   ```bash
   ns=data-engineering
   redis_password="$(openssl rand -hex 16)"
   kubectl -n "$ns" create secret generic data-eng-airflow-fernet-key \
     --from-literal=fernet-key="$(openssl rand -base64 32 | tr '+/' '-_')"
   kubectl -n "$ns" create secret generic data-eng-airflow-api-secret-key \
     --from-literal=api-secret-key="$(openssl rand -hex 32)"
   kubectl -n "$ns" create secret generic data-eng-airflow-jwt-secret \
     --from-literal=jwt-secret="$(openssl rand -hex 32)"
   kubectl -n "$ns" create secret generic data-eng-airflow-redis \
     --from-literal=password="$redis_password"
   kubectl -n "$ns" create secret generic data-eng-airflow-broker-url \
     --from-literal=connection="redis://:${redis_password}@data-eng-redis:6379/0"
   ```

4. Apply the Application from a cluster with ArgoCD installed:

```bash
kubectl apply -f examples/argocd/application.yaml
```

## Notes

- Application tracks `main` and renders chart root with `values-nebari.yaml`
  followed by `values-argocd.yaml`. Pin `targetRevision` to reviewed release commit.
- Configure [GitSync](https://packs.nebari.dev/data-engineering-pack/airflow/#dag-delivery)
  and [connection injection](https://packs.nebari.dev/data-engineering-pack/airflow/#connections)
  in deployment values when needed.
- The Helm release name is fixed to `data-eng` so generated NebariApp names are predictable.
- The destination namespace is labeled with `nebari.dev/managed=true` through ArgoCD managed namespace metadata.
- Hostnames are derived as `airflow.<baseDomain>`, `lineage.<baseDomain>`, and
  `api.lineage.<baseDomain>` unless explicitly overridden.
- Inline `helm.values` overrides selected profile settings.
- The Application uses sync wave `10`, matching the NIC software-pack ordering convention.
- `ServerSideApply=true` is enabled to align with Nebari/NIC reconciliation patterns.
- If your DAG repo is private, create and reference `airflow.dags.gitSync.credentialsSecret`.
  For private GitHub organizations that disable deploy keys, use HTTPS
  credentials from a fine-scoped token or GitHub App installation token.

## Upgrading From Generated Secrets

Earlier versions of this example let the Airflow chart generate the Fernet key,
API secret key, JWT secret, Redis password and broker URL. Argo CD replaced them
with new random values on every new revision. Before syncing this version:

1. Copy the current Fernet key into the new Secret, so saved connections and
   variables stay readable:

   ```bash
   kubectl -n data-engineering create secret generic data-eng-airflow-fernet-key \
     --from-literal=fernet-key="$(kubectl -n data-engineering get secret data-eng-fernet-key \
       -o jsonpath='{.data.fernet-key}' | base64 -d)"
   ```

   If connections already fail with `InvalidToken`, the key was replaced
   earlier. Recreate those connections.
2. Create the other four Secrets with new values, as in step 3 above.

Redis and the Airflow pods restart once during the sync. Users sign in again.
Argo CD prunes the old API secret key and JWT Secrets. The old hook Secrets
`data-eng-fernet-key`, `data-eng-redis-password` and `data-eng-broker-url` are
no longer used. Delete them after the sync.

## Bootstrap Jobs

For bootstrap Job lifecycle, environment requirements and recovery limits, see
[ArgoCD deployment guidance](https://packs.nebari.dev/data-engineering-pack/deployment/#argocd--gitops).
