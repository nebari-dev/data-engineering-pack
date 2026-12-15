# Ukeire on Dagster

Run from repository root on local Kind after [Dagster setup](../../../addons/dagster/README.md). Use a dedicated workspace. This example replaces the workspace server list. Dagster and Airflow can use the same delivery code. Give each installation its own store.

## Install

Set `KIND_CLUSTER` to the name of the local cluster running Dagster. Keep `DAGSTER_NAMESPACE` and `DAGSTER_HOSTNAME` from Dagster setup. Choose a fresh `STORE_NAMESPACE` named `ukeire-<suffix>`. Use a clean checkout. Initialization reads committed files and needs package index access.

```sh
export KUBE_CONTEXT="kind-${KIND_CLUSTER:?}"
export HELM_KUBECONTEXT="$KUBE_CONTEXT"
export DAGSTER_NAMESPACE="${DAGSTER_NAMESPACE:?}" STORE_NAMESPACE="${STORE_NAMESPACE:?}"
export DAGSTER_IMAGE="ukeire-dagster:$(git rev-parse --short=12 HEAD)"
make -C examples/ukeire dagster-image
kind load docker-image "$DAGSTER_IMAGE" --name "$KIND_CLUSTER"
```

Create a private `examples/ukeire/dagster.env` once. Set distinct passwords for the store administrator and four [login roles](permissions.md#names-in-code). Preserve `UKEIRE_INSTANCE_ID` across upgrades.

```sh
(
  set -eC
  umask 077
  {
    for key in STORE_ADMIN_PASSWORD SOURCE_DB_PASSWORD TARGET_PUBLISHER_PASSWORD \
      TARGET_VALIDATOR_PASSWORD TARGET_READER_PASSWORD
    do
      printf '%s=%s\n' "$key" "$(openssl rand -hex 24)"
    done
    python3 -c 'import uuid; print("UKEIRE_INSTANCE_ID=" + str(uuid.uuid4()))'
  } > examples/ukeire/dagster.env
)
make -C examples/ukeire ENV_FILE=dagster.env STORE_INIT_IMAGE="$DAGSTER_IMAGE" store-up store-init dagster-secret

values=examples/ukeire/deploy/dagster/values.yaml
version=$(helm dependency list addons/dagster | awk '$1=="dagster" {print $2}')
helm upgrade --install ukeire-code dagster/dagster-user-deployments \
  --version "${version:?}" -n "${DAGSTER_NAMESPACE:?}" -f "$values" \
  --set-string "deployments[0].image.repository=${DAGSTER_IMAGE%:*},deployments[0].image.tag=${DAGSTER_IMAGE##*:}" --wait
helm upgrade --install dagster addons/dagster -n "$DAGSTER_NAMESPACE" -f "$values" \
  --set-string nebariapp.hostname="${DAGSTER_HOSTNAME:?}" --wait
```

Code server and run Pods receive all four database logins and Dagster metadata credentials. Database roles enforce separate grants within one trusted workload. Keep store administrator credentials out of Dagster.

## Verify publication

Open Dagster from Launchpad. Run the full `ukeire_orders` job for partition `1995-09`. Follow the [four runs](running.md#demo-scenario) using `make -C examples/ukeire ENV_FILE=dagster.env` for source commands. Wait for each run before changing source data.

* Inspect `order_contract` on `staged_orders`. A failed check blocks `accepted_orders`. Readers keep the previous delivery.
* Reexecution stays bound to the original delivery. After correction, start a fresh run. Compare `accepted_orders` data versions after correction and replay.
* Backfill September alone. Other months retain their delivery IDs. [Check publication in PostgreSQL](running.md#inspecting-results) using the same environment file.

Launching `accepted_orders` alone skips preparation and validation for that request. Partitioned checks are in preview. Dagster records native asset lineage. Marquez integration remains specific to Airflow.

## Teardown

Drain runs. These commands restore the original empty workspace and discard any other Helm overrides. Store data has a [separate lifecycle](running.md#reset-and-teardown).

```sh
helm upgrade dagster addons/dagster -n "${DAGSTER_NAMESPACE:?}" --reset-values \
  --set-string nebariapp.hostname="${DAGSTER_HOSTNAME:?}" --wait
helm uninstall ukeire-code -n "$DAGSTER_NAMESPACE" --wait
kubectl --context "${KUBE_CONTEXT:?}" -n "$DAGSTER_NAMESPACE" delete secret ukeire-runtime
```
