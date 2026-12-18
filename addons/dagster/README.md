# Dagster on Nebari

Use one dedicated namespace and one trusted team. Any user who can sign in through Keycloak can launch runs by default. On shared clusters, set `nebariapp.auth.groups` to the groups allowed to use Dagster. Restrict direct access to internal Services.

Run from repository root with Helm 3.18.6. With Helm 4, add `--skip-schema-validation` to `helm upgrade --install` because chart schemas contain external references. Set `KUBE_CONTEXT` and `DAGSTER_NAMESPACE` for your Nebari cluster.

Save these settings as `dagster-values.yaml`. Choose a hostname covered by gateway DNS and TLS. Set `groups` to `[]` to allow all authenticated users.

```yaml
nebariapp:
  hostname: <dagster-hostname>
  auth:
    groups: [<keycloak-group>]
```

```sh
export HELM_KUBECONTEXT="${KUBE_CONTEXT:?}"
helm repo add dagster "$(helm dependency list addons/dagster | awk '$1=="dagster" {print $3}')"
helm dependency build addons/dagster
kubectl --context "$KUBE_CONTEXT" create namespace "${DAGSTER_NAMESPACE:?}"
kubectl --context "$KUBE_CONTEXT" label namespace "$DAGSTER_NAMESPACE" nebari.dev/managed=true
openssl rand -hex 32 | tr -d '\n' |
  kubectl --context "$KUBE_CONTEXT" -n "$DAGSTER_NAMESPACE" create secret generic dagster-db \
    --from-file=postgresql-password=/dev/stdin
helm upgrade --install dagster addons/dagster -n "$DAGSTER_NAMESPACE" \
  -f dagster-values.yaml --wait
kubectl --context "$KUBE_CONTEXT" -n "$DAGSTER_NAMESPACE" get nebariapp dagster \
  -o jsonpath='{range .status.conditions[*]}{.type}={.status}{"\n"}{end}'
```

Keep database Secret across upgrades. Confirm Ready, RoutingReady, TLSReady and AuthReady, then open Dagster in Launchpad. Default workspace starts empty. Upstream chart allows unlimited concurrent runs. Set limits in deployment values to match cluster capacity.

Dagster stores structured events in PostgreSQL. Use Kubernetes logs for worker output. Review runtime licenses before redistribution. Dagster PostgreSQL integration includes `psycopg2-binary`.
