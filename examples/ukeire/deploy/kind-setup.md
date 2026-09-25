# Kind setup

Requires installed DE Pack release `data-eng` in namespace `data-engineering` on context `kind-ukeire`. Run commands from `examples/ukeire`.

```sh
cp example.env local.env
```

`example.env` supplies disposable local passwords. Override them in ignored `local.env` for shared clusters.
Set distinct `APP_IMAGE` tag in `local.env` for each deployed build. Use same environment file for build, load, and DAG deployment.

```sh
export ENV_FILE=local.env
export KUBE_CONTEXT=kind-ukeire

make setup
make dag-bootstrap
helm upgrade data-eng ../.. \
  --kube-context "$KUBE_CONTEXT" \
  --namespace data-engineering \
  --reuse-values \
  --values deploy/airflow-values.yaml \
  --wait --timeout 20m

make image
make image-load
make store-up
make store-init
make dag-deploy
```

`dag-bootstrap` installs Airflow ignore rule before chart mounts ConfigMap. `dag-deploy` checks initialized target schema and DAG discovery.
