# Dagster on Nebari

Install Dagster as a separate Helm release on Nebari. The chart includes PostgreSQL for Dagster metadata and registers Dagster in Launchpad.

## Configure

From the repository root, save `dagster-values.yaml` with a hostname covered by Nebari gateway DNS and TLS. On a shared cluster, list the Keycloak groups allowed to launch runs. `groups: []` allows every authenticated user. Restrict direct access to internal Dagster Services.

```yaml
nebariapp:
  hostname: <dagster-hostname>
  auth:
    groups: [<keycloak-group>]
```

## Install

Set `KUBE_CONTEXT` to your Nebari context and `DAGSTER_NAMESPACE` to a dedicated namespace. Use Helm 3.18.6. With Helm 4, add `--skip-schema-validation` to `helm upgrade --install` for the chart's external schema references.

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
kubectl --context "$KUBE_CONTEXT" -n "$DAGSTER_NAMESPACE" wait \
  --for=condition=Ready nebariapp/dagster --timeout=5m
```

Open Dagster from Launchpad and sign in with Keycloak. The workspace starts empty. To add a code location, follow the [Ukeire walkthrough](../../examples/ukeire/docs/dagster.md).

## Operate

- Upgrade with the same Helm command and retain `dagster-db` and its PostgreSQL volume.
- Set run concurrency limits for cluster capacity. The default run queue has no limit.
- View run events in Dagster and use Kubernetes Pod logs for stdout and stderr.
- Review runtime licenses before redistribution. Dagster's PostgreSQL integration includes `psycopg2-binary`.
