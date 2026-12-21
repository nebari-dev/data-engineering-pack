# Argo CD Example

1. Register pack repository with Argo CD. Confirm NIC's `nebari-apps`
   AppProject permits this repository and destination namespace. If your
   cluster uses another project for packs, adjust `spec.project`.
2. Set `spec.source.targetRevision` to reviewed commit and
   `global.nebari.baseDomain` in `spec.source.helm.values`.
3. Create and label destination namespace `data-engineering` with
   `nebari.dev/managed=true`. Provision these Secrets there and keep values
   stable across syncs.

   | Secret | Key | Value |
   |---|---|---|
   | `data-eng-marquez-postgresql` | `postgres-password`, `password` | Marquez database administrator and user passwords |
   | `data-eng-airflow-fernet-key` | `fernet-key` | Fernet key that encrypts Airflow connections and variables |
   | `data-eng-airflow-api-secret-key` | `api-secret-key` | random string that signs API server sessions |
   | `data-eng-airflow-jwt-secret` | `jwt-secret` | random string that signs Airflow task tokens |
   | `data-eng-airflow-redis` | `password` | Redis password |
   | `data-eng-airflow-broker-url` | `connection` | `redis://:<redis-password>@data-eng-redis:6379/0`, with the same password |

   For disposable test clusters, generate credentials once before initial sync.

   ```bash
   ns=data-engineering
   kubectl -n "$ns" create secret generic data-eng-marquez-postgresql \
     --from-literal=postgres-password="$(openssl rand -hex 24)" \
     --from-literal=password="$(openssl rand -hex 24)"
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

4. Apply Application to target cluster.

   ```bash
   kubectl apply -f examples/argocd/application.yaml
   ```

Configure [GitSync](https://packs.nebari.dev/data-engineering-pack/airflow/#dag-delivery)
and [connection injection](https://packs.nebari.dev/data-engineering-pack/airflow/#connections)
in `spec.source.helm.values` when needed.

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

   If decryption fails with `InvalidToken`, recover original Fernet key
   from backup before replacing saved connections or variables.
2. Create Airflow API, JWT, Redis and broker Secrets from step 3.
   Keep existing Marquez PostgreSQL credentials when reusing storage.

Redis and the Airflow pods restart once during the sync. Users sign in again.
Argo CD prunes the old API secret key and JWT Secrets. The old hook Secrets
`data-eng-fernet-key`, `data-eng-redis-password` and `data-eng-broker-url` are
no longer used. Delete them after the sync.

## Bootstrap Jobs

For bootstrap Job lifecycle, environment requirements and recovery limits, see
[ArgoCD deployment guidance](https://packs.nebari.dev/data-engineering-pack/deployment/#argocd--gitops).
