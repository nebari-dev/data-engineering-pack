# Data contract

![Contract and validator boundary](figure-5-contract.svg)

Data Contract CLI measures, and the gate decides. Gate code around the rule engine rejects malformed contracts, binds every rule to one delivery, turns the report into a decision and records it through validator role. An exception from Data Contract CLI fails the task without recording a decision, and the delivery stays pending.

[contracts/orders.yaml](../contracts/orders.yaml) is an Open Data Contract Standard v3.2.0 document. Data Contract CLI reads it and runs its quality rules against target database.

## Contract file

![Contract file elements and their effect](figure-6-contract-file.svg)

Markers 1 to 6 change how the gate behaves. Scope, rule ids, thresholds and reconciliation SQL carry the business rule. Identity and connection lines are checked by load_contract() and decision(). Marker 7 lines are documentation and are excluded from contract fingerprint.

## Rules

| Rule id | Checks | Passes when |
|---|---|---|
| nonempty | delivery contains orders | order count greater than 0 |
| order-charge-match | each order total equals sum of its line charges after discount and tax, truncated to cents | inconsistent order count is 0 |

Orders without line items fail order-charge-match. [Contract SQL](../contracts/orders.yaml) calculates each line amount with two truncations before summing. Its `evaluated` CTE defines checked orders. Its `violations` CTE defines failures. Data Contract CLI counts those failures.

## Held diagnostics

For held order-charge-match failures, [sql_evidence.py](../src/contract_delivery/sql_evidence.py) reuses the contract's evaluated and violations CTEs with [reconciliation_evidence.sql](../sql/orders/reconciliation_evidence.sql). One diagnostic statement runs as reader in a read only transaction and returns checked and failed counts plus at most 10 ordered examples. Other failed rules retain their ids without reconciliation counts. Evidence query digest covers generated SQL, sqlglot version and example limit. Evidence failure does not change held decision.

## Rule requirements

Every SQL rule must:

- set `type: sql`
- contain active `'${DELIVERY_ID}'::uuid` binding, replaced by gate with id of delivery under check. Query author must keep population scoped to that delivery
- reference tables as `"${schema}".table`, replaced by Data Contract CLI with server schema

load_contract() rejects a contract that is not active, does not declare exactly one named server, misses or repeats a required rule id, has a query rule without `type: sql` or has a SQL rule without ${DELIVERY_ID}. It also requires order-charge-match to use supported `evaluated` and `violations` CTEs and a final `COUNT(*)`. decision() requires each report to carry the contract's id and version. Check a changed contract locally:

```bash
make ENV_FILE=local.env contract-check
```

The contract declares exactly one server. Its connection values come from TARGET_DB_\* environment variables. Credentials come from DATACONTRACT_POSTGRES_USERNAME and DATACONTRACT_POSTGRES_PASSWORD, set to reader role (TARGET_READER_USER) in validator Secret.

## Fingerprints

![Digests and questions they answer](figure-7-fingerprints.svg)

| Digest | Built from | Decides |
|---|---|---|
| Input digest | SHA 256 over sorted per row hashes of selected source order and line item values | whether source data changed since month's latest delivery |
| Contract fingerprint | parsed contract configuration without contract and rule names and contract, model and rule descriptions | part of execution digest |
| Execution digest | contract fingerprint, Data Contract CLI version, gate schema functions, staged column types | whether covered validation inputs changed |

In a valid active contract, a change to any covered field changes execution digest. The next new request then stages and checks a new delivery, and a retry of an earlier request is refused.

| Change | Effect on next run |
|---|---|
| Rule name or description | No new delivery. Existing deliveries and replays stay valid. |
| Rule SQL, threshold, new rule | Execution digest changes. Next run creates and validates new delivery. Replaying old request is refused. |
| Gate SQL function or Data Contract CLI version | Same as rule change, both are part of execution digest. |
| Application code, including decision() | Execution digest unchanged. Decided deliveries keep their status. Pending deliveries use new code. |
| Month's source rows | Input digest changes. Next run creates new delivery. |
| Nothing | Run binds to month's latest delivery and copies no rows. Pending or validated delivery resumes and can move pointer. Published, held or stale delivery leaves pointer unchanged. |

## Changing rules

The contract is copied into the application image. A change reaches task pods through a rebuilt image:

```bash
make ENV_FILE=local.env contract-check
make ENV_FILE=local.env image image-load
make ENV_FILE=local.env airflow-run
```

## What the contract does not solve

| Risk | Protection today | Remaining limit |
|---|---|---|
| Diagnostics drifting from rule | held diagnostics reuse evaluated and violations CTEs from contract | parser checks shape only, business meaning and row grain unchecked |
| Reusing obsolete validation | execution digest | covered changes detected, semantic correctness unchecked |
| Rendered evidence SQL | sqlglot pinned, its version and rendered query stored in evidence digest | diagnostics run sqlglot rendering of rule CTEs, equivalence rests on that round trip |
| Invalid business definition | review and scenario tests with fixed expected totals | consistent but incorrect formula can still pass |
| Missing or stale input | nonempty and order-charge-match | missing individual orders, stale source and offsetting line errors undetected, as contract limitations field states |

Contract SQL is the only copy of reconciliation arithmetic. Scenario tests check it against fixed totals from the bundled source, for example order 1575 declared $237,999.69 and calculated $238,537.34. Review remains necessary when the business definition changes.
