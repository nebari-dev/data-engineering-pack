# Dagster on Nebari

Install Dagster as a separate Helm release on Nebari. The chart includes PostgreSQL for Dagster metadata and registers Dagster in Launchpad.

Webserver and daemon use upstream Dagster by default. To mirror this image to GHCR,
run **Dagster image** on `main`. Use repository and digest from
workflow summary for `dagster.dagsterWebserver.image` and `dagster.dagsterDaemon.image`.
Mirrored package is private. List image pull Secret in `dagster.imagePullSecrets`.
Keep example images in their own code locations.

## Configure

By default, `groups: []` lets every authenticated Keycloak user launch runs.
With nebari-operator v0.1.0, listing groups hides Dagster in Launchpad from
users outside those groups. They can still open Dagster directly.

To restrict access by group, use [nebari-operator v0.2.0 or later](https://github.com/nebari-dev/nebari-operator/blob/v0.2.0/docs/reconcilers/authentication.md#group-based-access-control)
and Envoy Gateway v1.2.0 or later.

Save `dagster-values.yaml` in repository root. Check that Nebari gateway DNS
and TLS cover your Dagster hostname. Restrict direct access to internal Dagster Services.

```yaml
nebariapp:
  hostname: <dagster-hostname>
  auth:
    groups: [<keycloak-group>]
```

## Install

Set `KUBE_CONTEXT` to your Nebari context and `DAGSTER_NAMESPACE` to your dedicated namespace. Match [CI’s Helm version](../../.github/workflows/lint.yaml).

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
  -f dagster-values.yaml --skip-schema-validation --wait
kubectl --context "$KUBE_CONTEXT" -n "$DAGSTER_NAMESPACE" wait \
  --for=condition=Ready nebariapp/dagster --timeout=5m
```

If you listed groups, test `https://<dagster-hostname>/` in separate browser
sessions before adding code. After login, members should see Dagster and
users outside all listed groups should receive HTTP 403.

Open Dagster from Launchpad. Workspace starts empty. Follow [Ukeire walkthrough](../../examples/ukeire/docs/dagster.md) to add your first code location.
