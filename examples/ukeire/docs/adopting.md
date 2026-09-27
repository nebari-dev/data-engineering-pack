# Adoption

![Contract and validator boundary](figure-5-contract.svg)

The gate separates dataset specific parts from mechanics designed to stay the same. Current code still names the orders dataset in several places, listed below.

## Dataset specific

| Part | Files |
|---|---|
| Contract with SQL rules scoped by ${DELIVERY_ID} | contracts/orders.yaml |
| Staged tables and accepted views | sql/staging.sql, sql/publication.sql |
| Source read, copy and row hashing | sql/select_orders.sql, sql/select_lineitems.sql, sql/insert_order.sql, sql/insert_lineitem.sql, sql/source_digest.sql |
| Shared business functions | sql/tpch_functions.sql |
| Held diagnostics | sql/violations.sql |
| Source grants | sql/source_access.sql |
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

Replace validate() and the report checks in decision() in [src/contract_delivery/validation.py](../src/contract_delivery/validation.py). decision() must still map a complete report to validated or held and anything else to pending. Execution digest records datacontract-cli version, together with staged column types and database functions, and changes when any of them change.

## Production differences

The demo keeps source and target in one Postgres instance with one superuser, bakes the contract into the image and changes source data with demo commands. Store targets in scripts/cluster.sh accept only bundled ukeire-store. A production deployment provisions its own databases, points SOURCE_DB_\* at the real source, uses separate administrators, adds a consumer role for accepted views and defines database retention and teardown independently from the pack release.
