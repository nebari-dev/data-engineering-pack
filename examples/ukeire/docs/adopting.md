# Adoption

![Contract and validator boundary](figure-5-contract.svg)

The gate separates dataset specific parts from mechanics designed to stay the same. Current code still names the orders dataset in several places, listed below.

## Dataset specific

| Part | Files |
|---|---|
| Contract with SQL rules scoped by ${DELIVERY_ID} | contracts/orders.yaml |
| Staged tables and accepted views | sql/setup/staging.sql, sql/setup/publication.sql |
| Source read, copy and row hashing | sql/orders/select_orders.sql, sql/orders/select_lineitems.sql, sql/orders/insert_order.sql, sql/orders/insert_lineitem.sql, sql/orders/source_digest.sql |
| Held diagnostics | src/contract_delivery/sql_evidence.py, sql/orders/reconciliation_evidence.sql |
| Source grants | sql/setup/source_access.sql |
| Reporting period parameter | dags/ukeire_orders.py |
| Contract path and required rule ids | CONTRACT_PATH, REQUIRED_RULES in src/contract_delivery/validation.py |
| Staged table names | store.py, validation.py, lineage.py in src/contract_delivery/ |
| Held evidence fields | failure_evidence() in src/contract_delivery/validation.py |

Row hashing must cover every column the delivery copies. A column outside the hash can change without producing a new delivery.

## Mechanics designed to stay the same

- request binding and reuse by input and execution digest
- sealing of registered deliveries
- two credential decision: validator records, publisher publishes
- pointer publication by observation sequence
- per schema locking and lineage effects

## Replacing Data Contract CLI

Replacing Data Contract CLI affects load_contract(), validate(), decision(), failure_evidence() and execution_digest() in [src/contract_delivery/validation.py](../src/contract_delivery/validation.py). The replacement must supply a parsed contract and complete rule results, preserve pending for incomplete reports, and contribute its version to execution digest. Reconciliation diagnostics also depend on supported SQL shape in sql_evidence.py.

## Production differences

The demo keeps source and target in one Postgres instance with one superuser, delivers the contract through GitSync and changes source data with demo commands. Store targets in scripts/cluster.sh accept only the bundled store. Connecting another source requires adapting PostgreSQL source queries, row hashing, grants and deployment. Changing SOURCE_DB_\* settings alone is insufficient. A production deployment provides its own database administration, consumer access, retention and teardown independently from the pack release.
