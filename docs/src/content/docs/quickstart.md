---
title: Quickstart
description: "Install the demo profile on a Nebari cluster and see a lineage event in Marquez."
---

Demo installs keep state in Kubernetes. See [Production](/deployment/#production)
for external databases and durable credentials.

## Before you start

- Check [Nebari prerequisites](/installation/#prerequisites), including DNS and storage.
- Install Git, Bash, Helm and `kubectl`. Confirm permission to create and label namespaces.
- Set `NEBARI_BASE_DOMAIN` to your cluster domain. Use random alphanumeric
  characters for `MARQUEZ_POSTGRES_PASSWORD` and reuse this password for upgrades.

## 1. Build chart dependencies

```bash
git clone https://github.com/nebari-dev/data-engineering-pack.git
cd data-engineering-pack

bash scripts/build-chart-dependencies.sh
```

## 2. Prepare the namespace

```bash
kubectl create namespace data-engineering --dry-run=client -o yaml | kubectl apply -f -
kubectl label namespace data-engineering nebari.dev/managed=true --overwrite
```

## 3. Install

For [private CA trust](/airflow/#private-ca-trust), confirm `nebari-trust-bundle`
exists in `data-engineering` and add `-f values-nebari-ca.yaml` after `-f values-nebari.yaml`.

```bash
helm upgrade --install data-eng . \
  --namespace data-engineering \
  -f values-nebari.yaml \
  --set-string global.nebari.baseDomain="${NEBARI_BASE_DOMAIN:?}" \
  --set airflow.dags.gitSync.enabled=false \
  --set airflow.connections.enabled=false \
  --set-string marquez.postgresql.auth.password="${MARQUEZ_POSTGRES_PASSWORD:?}"
```

These overrides skip demo [GitSync](/airflow/#dag-delivery) and
[connection](/airflow/#connections) Secrets.

## 4. Wait for readiness

```bash
kubectl -n data-engineering wait nebariapp -l app.kubernetes.io/instance=data-eng \
  --for=condition=Ready --timeout=180s
kubectl -n data-engineering get pods
```

Wait for migrations to complete, workloads to become ready and each
`NebariApp` to report `Ready`. For troubleshooting, see
[NebariApp Is Not Ready](/troubleshooting/#nebariapp-is-not-ready).

Before first login, ask your Keycloak administrator to add your account to
`airflow-viewer` or another [Airflow access group](/airflow/#roles-and-groups).

## 5. Send a lineage event

```bash
./scripts/emit-openlineage-smoke.sh
```

Open `https://lineage.<baseDomain>/` through Keycloak. Look for job
`nebari_pack_smoke` in namespace `nebari-pack-smoke`.

Open `https://airflow.<baseDomain>/`, complete Keycloak login and confirm
Airflow UI opens. To check lineage from Airflow execution, run
[Smoke Test](/lineage/#smoke-test).

## Clean up

```bash
helm -n data-engineering uninstall data-eng
```

Check retained volume claims before reinstalling. Keep shared namespaces intact.
