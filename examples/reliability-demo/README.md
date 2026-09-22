# Reliability Demo

Minimal reliability demo shows one contract around business data publication.

Production style dashboard reads only trusted published data. Bad proposed update can finish computation but stays blocked, leaving dashboard unchanged. Corrected update passes contract and replaces published data.

## Run

```bash
cd examples/reliability-demo
make setup
make format
make lint
export KUBE_CONTEXT="$(kubectl config current-context)"
make store-up
make load-baseline
make dashboard-serve
```

Open dashboard at `http://127.0.0.1:8042`.

`make load-baseline` resets demo schemas and publishes January through November.

Run deliveries from another terminal:

```bash
make simulate-bad
make status
make simulate-good
make status
```

Faulty December delivery omits correction affecting September. Corrected December delivery includes it.

Dashboard refreshes from generated `dashboard/state.json` every two seconds. Delivery targets update this file after store state changes.

## Optional PostgreSQL connection

Use PostgreSQL connection string from same Kubernetes cluster:

```text
postgresql+psycopg2://superset_reader:superset_reader@reliability-store.reliability-demo.svc.cluster.local:5432/reliability
```

Default reader password is `superset_reader`. Override it with `STORE_READER_PASSWORD`.

Dashboard tables:

```text
reliability_demo_dashboard.sales_monthly
reliability_demo_dashboard.delivery_status
```

## What demo proves

Dashboard remains stable when proposed update violates contract. Corrected update publishes through same path after contract passes.
