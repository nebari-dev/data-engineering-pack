# Ukeire on Dagster

Run from repository root after [Dagster setup](../../../addons/dagster/README.md). Use a separate store for each installation. The deployment owner manages workspace registration.

## Install code location

Create `examples/ukeire/dagster.env` with these settings. Use `chmod 600 examples/ukeire/dagster.env` before entering credentials. Choose five distinct passwords using letters and digits and set `UKEIRE_INSTANCE_ID` to a new UUID. Reuse the file across upgrades.

```dotenv
STORE_ADMIN_PASSWORD=
SOURCE_DB_PASSWORD=
TARGET_PUBLISHER_PASSWORD=
TARGET_VALIDATOR_PASSWORD=
TARGET_READER_PASSWORD=
UKEIRE_INSTANCE_ID=
```

Set `KUBE_CONTEXT` and `DAGSTER_NAMESPACE` to match Dagster setup. Choose a fresh store namespace named `ukeire-<suffix>`.

```sh
export KUBE_CONTEXT='<kube-context>'
export DAGSTER_NAMESPACE='<dagster-namespace>'
export STORE_NAMESPACE='ukeire-<suffix>'
export HELM_KUBECONTEXT="$KUBE_CONTEXT"
export ENV_FILE=dagster.env
```

### Hosted demos

For Linux amd64, run [Ukeire on main](https://github.com/nebari-dev/data-engineering-pack/actions/workflows/ukeire.yaml?query=branch%3Amain+event%3Aworkflow_dispatch) to publish to GHCR. Copy `UKEIRE_SOURCE_REVISION` and `DAGSTER_IMAGE` from the run summary. Verify your cluster can pull that digest.

Tags matching `dagster-demo:ukeire-sha-<commit>` contain Ukeire code and dependencies for the code server and run pods. Tags matching `dagster-demo:sha-<commit>` are for the webserver and daemon.

### Local testing with Kind

Build and load the image into your Kind cluster from the current checkout.

```sh
DAGSTER_IMAGE=$(make --no-print-directory -C examples/ukeire dagster-image-ref)
export DAGSTER_IMAGE
make -C examples/ukeire dagster-image
kind load docker-image "$DAGSTER_IMAGE" --name "<kind-cluster>"
UKEIRE_SOURCE_REVISION=$(git rev-parse HEAD)
```

### Initialize and deploy

Store setup reads the image's source commit from your local checkout. The init Job needs access to a Python package index.

```sh
export DAGSTER_IMAGE="${DAGSTER_IMAGE:?}"
make -j1 -C examples/ukeire UKEIRE_SOURCE_REVISION="${UKEIRE_SOURCE_REVISION:?}" \
  store-up store-init dagster-secret dagster-deploy
```

`make dagster-secret` uses Python 3 to read `ukeire-settings` and `ukeire-roles` from the store namespace and create `ukeire-runtime` in the Dagster namespace. It refuses to overwrite different settings.

For image updates, set `DAGSTER_IMAGE` to the new tag or digest and rerun `dagster-deploy`.

Code server and run Pods receive all four database logins and Dagster metadata credentials. Database roles enforce separate grants within one trusted workload. Keep store administrator credentials out of Dagster.

## Register Ukeire

Edit `dagster-values.yaml` from Dagster setup. If the install has no saved values file, export its current overrides first.

```sh
helm get values dagster -n "${DAGSTER_NAMESPACE:?}" -o yaml > dagster-values.yaml
```

For a fresh installation, merge these settings into `dagster-values.yaml`. The value `-1` preserves unlimited runs outside Ukeire.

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

Apply workspace edits through your deployment process. For Helm installations, run this command.

```sh
helm upgrade dagster addons/dagster -n "${DAGSTER_NAMESPACE:?}" \
  -f dagster-values.yaml --skip-schema-validation --wait
```

## Verify publication

Run `make -C examples/ukeire dagster-check` to verify Dagster lists `ukeire_orders`. Open Dagster from Launchpad. For each step in the [demo scenario](running.md#demo-scenario), apply any listed source change with `make -C examples/ukeire` and run the full `ukeire_orders` job for partition `1995-09` to include preparation and validation. Wait for each run to finish before changing source data.

* Inspect `order_contract` on `staged_orders`. A failed check blocks `accepted_orders`. Readers keep the previous delivery.
* Reexecution stays bound to the original delivery. After correction, start a fresh run. Compare `accepted_orders` data versions after correction and replay.
* If a newer delivery is already live, `accepted_orders` fails without recording a materialization for the older delivery.
* [Check publication in PostgreSQL](running.md#inspecting-results) using the same environment file.

## Teardown

Drain Ukeire runs. Remove its workspace entry and concurrency rule. Restore prior settings if the workspace was empty before Ukeire. [Apply the values](#register-ukeire) and verify other code locations still load, then uninstall Ukeire.

```sh
helm uninstall ukeire-code -n "${DAGSTER_NAMESPACE:?}" --wait
kubectl --context "${KUBE_CONTEXT:?}" -n "$DAGSTER_NAMESPACE" delete secret ukeire-runtime
```

To remove the demo data, [delete the store](running.md#delete-demo-store).
