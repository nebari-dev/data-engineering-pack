# Reliability Demo

Minimal reliability demo shows one contract around business data publication.

Superset reads only trusted published data. Bad candidate delivery can finish computation but stays held, leaving dashboard unchanged. Corrected candidate passes contract and replaces published data.

## Run

```bash
cd examples/reliability-demo
make setup
make format
make lint
make store-up KUBE_CONTEXT=<context>
make load-baseline KUBE_CONTEXT=<context>
make simulate-bad KUBE_CONTEXT=<context>
make status KUBE_CONTEXT=<context>
make simulate-good KUBE_CONTEXT=<context>
make status KUBE_CONTEXT=<context>
```

## Superset connection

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

Dashboard remains stable when candidate data violates contract. Engineering can inspect held candidate reason without replacing last trusted published data.
