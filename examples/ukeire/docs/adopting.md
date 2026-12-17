# Adoption

Ukeire separates **reusable gate mechanics** (request binding, digest reuse, immutable sealed deliveries, `validator`/`publisher` separation, sequence-ordered pointer publication, locking, and lineage) from **dataset-specific pieces**.

## Adapting to another dataset

To gate a different dataset, replace the order-specific pieces:

- **Contract & rules:** Define your own ODCS contract with `${DELIVERY_ID}`-scoped SQL rules and held-diagnostic query.
- **Schema & SQL:** Replace the staged tables, accepted views, source queries, and row-hashing query.
- **DAG parameter:** Change the reporting period parameter if your dataset is not monthly.

> **Key invariant:** Your source row-hashing query must include every column copied into the delivery; any unhashed column can change without triggering a new delivery.

## Swapping the validation engine

If you replace Data Contract CLI, your validator wrapper must:

1. Parse the contract and return complete per-rule results.
2. Keep the delivery `pending` whenever a report is incomplete or errored.
3. Contribute the validator engine's version to the execution digest.

## Moving from the demo store to production

The `make store-*` commands only manage the single-pod Kubernetes PostgreSQL instance used for the local demo (which puts source and target on one server with one admin). In production:

- Provision and manage your own source and target PostgreSQL database(s) independently of DE Pack (changing `SOURCE_DB_*` variables alone is not enough—you also need your real source queries, hashing, and grants).
- Add a dedicated read-only consumer role on the accepted views (see [Permissions](permissions.md)).
- Manage backups, delivery retention, and teardown through your standard database operations.
