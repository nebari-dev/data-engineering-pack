# Ukeire on Dagster

Run from repository root on local Kind after [Dagster setup](../../../addons/dagster/README.md). Use a separate store for each installation. The deployment owner manages workspace registration.

## Install code location

Set `KIND_CLUSTER` to the name of the local cluster running Dagster. Keep `DAGSTER_NAMESPACE` from Dagster setup. Choose a fresh `STORE_NAMESPACE` named `ukeire-<suffix>`. Use a clean checkout. Initialization reads committed files and needs package index access.

```sh
export KUBE_CONTEXT="kind-${KIND_CLUSTER:?}"
export HELM_KUBECONTEXT="$KUBE_CONTEXT"
export DAGSTER_NAMESPACE="${DAGSTER_NAMESPACE:?}" STORE_NAMESPACE="${STORE_NAMESPACE:?}"
DAGSTER_IMAGE=$(make --no-print-directory -C examples/ukeire dagster-image-ref)
export DAGSTER_IMAGE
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
make -C examples/ukeire ENV_FILE=dagster.env \
  UKEIRE_SOURCE_REVISION="$(git rev-parse HEAD)" store-up store-init dagster-secret

make -C examples/ukeire ENV_FILE=dagster.env dagster-deploy
```

For later image updates, set `DAGSTER_IMAGE` to the new tag or digest and run `dagster-deploy` again. GitOps deployments can pin the digest in `deployments[0].image.digest` in their code release values. Local Helm 4 previews can pass `HELM_VALIDATION_FLAGS=--skip-schema-validation` for charts that reference external schemas.

Code server and run Pods receive all four database logins and Dagster metadata credentials. Database roles enforce separate grants within one trusted workload. Keep store administrator credentials out of Dagster.

## Register Ukeire

Set `DAGSTER_VALUES` to the complete deployment values file. For local setup without a file, start with current overrides.

```sh
DAGSTER_VALUES=$(mktemp)
helm get values dagster -n "${DAGSTER_NAMESPACE:?}" -o yaml > "$DAGSTER_VALUES"
```

For a fresh installation, merge these settings into `DAGSTER_VALUES`. The value `-1` preserves unlimited runs outside Ukeire.

```yaml
dagster:
  dagsterWebserver:
    workspace:
      enabled: true
      servers:
        - host: ukeire
          port: 3030
  concurrency:
    enabled: true
    runs:
      maxConcurrentRuns: -1
      tagConcurrencyLimits:
        - key: dagster/code_location
          value: ukeire
          limit: 1
```

For an existing workspace, append only the [code service](../deploy/dagster/values.yaml) and its tag limit. Helm replaces lists. Keep existing servers, limits and access settings. If `queuedRunCoordinator` already defines limits, append the tag limit there. If `workspace.externalConfigmap` is set, register the service in that ConfigMap.

Apply each workspace edit through the existing deployment process. For local Helm installations, run this command. With Helm 4, add `--skip-schema-validation`.

```sh
helm upgrade dagster addons/dagster -n "${DAGSTER_NAMESPACE:?}" -f "${DAGSTER_VALUES:?}" --wait
```

## Verify publication

Run `make -C examples/ukeire dagster-check` to verify that Dagster lists `ukeire_orders` at its registered code location. Open Dagster from Launchpad. Run the full `ukeire_orders` job for partition `1995-09`. Follow the [four runs](running.md#4-run-the-4-step-demo-scenario) using `make -C examples/ukeire ENV_FILE=dagster.env` for source commands. Wait for each run before changing source data.

* Inspect `order_contract` on `staged_orders`. A failed check blocks `accepted_orders`. Readers keep the previous delivery.
* Reexecution stays bound to the original delivery. After correction, start a fresh run. Compare `accepted_orders` data versions after correction and replay.
* If a newer delivery is already live, `accepted_orders` fails without recording a materialization for the older delivery.
* Backfill September alone. Other months retain their delivery IDs. [Check publication in PostgreSQL](running.md#inspecting-results) using the same environment file.

Launching `accepted_orders` alone skips preparation and validation for that request. Partitioned checks are in preview. Dagster records native asset lineage. Marquez integration remains specific to Airflow.

## Teardown

Drain queued and running Ukeire jobs. Remove only the Ukeire server and its tag limit from deployment values. Restore prior settings for an initially empty workspace. [Apply deployment values](#register-ukeire) and confirm other locations load before removing code and credentials. Store data has a [separate lifecycle](running.md#reset-and-teardown).

```sh
helm uninstall ukeire-code -n "${DAGSTER_NAMESPACE:?}" --wait
kubectl --context "${KUBE_CONTEXT:?}" -n "$DAGSTER_NAMESPACE" delete secret ukeire-runtime
```
