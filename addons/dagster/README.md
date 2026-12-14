# Dagster on Nebari

Experimental. Use one dedicated namespace and one trusted team. Gateway login protects browser access. Dagster OSS editors can launch code and manage runs. Restrict direct access to internal Services.

Set `NAMESPACE` and `HOSTNAME` for Dagster. Use Helm 3.18.6 for this spike. Chart validation fetches external Kubernetes schemas.

```sh
kubectl create namespace "$NAMESPACE"
kubectl label namespace "$NAMESPACE" nebari.dev/managed=true
openssl rand -hex 32 | tr -d '\n' |
  kubectl -n "$NAMESPACE" create secret generic dagster-db --from-file=postgresql-password=/dev/stdin
helm dependency build addons/dagster
helm upgrade --install dagster addons/dagster -n "$NAMESPACE" \
  --set-string nebariapp.hostname="$HOSTNAME" --wait
kubectl -n "$NAMESPACE" get nebariapp dagster
```

Keep database Secret across upgrades. Confirm Ready, RoutingReady, TLSReady and AuthReady before opening Dagster in Launchpad. Install code locations separately. Default workspace starts empty.
