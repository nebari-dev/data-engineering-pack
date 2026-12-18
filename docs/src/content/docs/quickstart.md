---
title: Quickstart
description: "Install the demo profile on a Nebari cluster and see a lineage event in Marquez."
---

This is the shortest path from nothing to Airflow and Marquez running on a
Nebari cluster, with one lineage event visible. It uses the demo profile, which
keeps all state in the cluster. Do not use it for production. See
[Deployment Profiles](/deployment/) for that.

## Before you start

You need:

- A Nebari (NIC) cluster with the Nebari operator, Envoy Gateway,
  cert-manager, and Keycloak running. CI pins the operator version it tests
  against in the
  [integration workflow](https://github.com/nebari-dev/data-engineering-pack/blob/main/.github/workflows/test-integration.yaml).
- DNS for `airflow.<baseDomain>`, `lineage.<baseDomain>`, and
  `api.lineage.<baseDomain>` pointing at the gateway.
- A default StorageClass.
- `helm` 3, `kubectl`, and a checkout of this repository.
- A Keycloak user you can log in with.

## 1. Build chart dependencies

```bash
git clone https://github.com/nebari-dev/data-engineering-pack.git
cd data-engineering-pack

helm repo add apache-airflow https://airflow.apache.org
helm repo add bitnami https://charts.bitnami.com/bitnami
helm dependency build charts/marquez
helm dependency build .
```

## 2. Prepare the namespace

The operator only reconciles `NebariApp` resources in namespaces that opt in.

```bash
kubectl create namespace data-engineering --dry-run=client -o yaml | kubectl apply -f -
kubectl label namespace data-engineering nebari.dev/managed=true --overwrite
```

## 3. Install

```bash
helm upgrade --install data-eng . \
  --namespace data-engineering \
  -f values-nebari.yaml \
  --set global.nebari.baseDomain=<nebari-base-domain> \
  --set airflow.dags.gitSync.enabled=false \
  --set airflow.connections.enabled=false \
  --set marquez.postgresql.auth.password=<marquez-password>
```

This turns off the demo profile's DAG GitSync and connection bootstrap, so you
do not need the demo repository or its secrets.

:::caution
The demo profile gives every Keycloak user the Airflow **Admin** role. Read
[Airflow Keycloak SSO](/airflow/#keycloak-sso) before you let other people in.
:::

## 4. Wait for readiness

```bash
kubectl -n data-engineering get pods -w
kubectl -n data-engineering get nebariapp
```

Each `NebariApp` should report `Ready`. If one does not, see
[NebariApp Is Not Ready](/troubleshooting/#nebariapp-is-not-ready).

## 5. Send a lineage event

```bash
./scripts/emit-openlineage-smoke.sh
```

Open `https://lineage.<baseDomain>/`, log in through Keycloak, and look for the
`nebari_pack_smoke` job.

Open `https://airflow.<baseDomain>/` and choose **Sign In with keycloak**.

## Next steps

- Load your own DAGs with [GitSync](/airflow/#dag-delivery).
- Run the DAG-based lineage check in [Smoke Test](/lineage/#smoke-test).
- Try [Ukeire](https://github.com/nebari-dev/data-engineering-pack/blob/main/examples/ukeire/README.md),
  an optional Airflow example that validates monthly order data before publishing it.
- Move to a [hardened or production profile](/deployment/).

## Clean up

```bash
helm -n data-engineering uninstall data-eng
kubectl delete namespace data-engineering
```

Deleting the namespace also deletes the PostgreSQL volumes and their data.
