# Data contract

![Contract and validator boundary](figure-5-contract.svg)

Data Contract CLI measures, and the gate decides. Gate code around the rule engine rejects malformed contracts, binds every rule to one delivery, turns the report into a decision and records it through validator role. An exception from Data Contract CLI fails the task without recording a decision, and the delivery stays pending.

[contracts/orders.yaml](../contracts/orders.yaml) is an Open Data Contract Standard v3.2.0 document. Data Contract CLI reads it and runs its quality rules against target database.

## Contract file

![Contract file elements and their effect](figure-6-contract-file.svg)

Marked lines change how the gate behaves. Scope, rule ids, thresholds and the shared calculation carry the business rule. Identity, connection, names and descriptions support it. Every covered field also feeds the contract fingerprint described below.

## Rules

| Rule id | Checks | Passes when |
|---|---|---|
| nonempty | delivery contains orders | order count greater than 0 |
| order-charge-match | each order total equals sum of its line charges after discount and tax, truncated to cents | inconsistent order count is 0 |

Orders without line items fail order-charge-match. Line charges use tpch.line_item_total_amount() from [sql/tpch_functions.sql](../sql/tpch_functions.sql), the same function source preparation uses.

## Rule requirements

Every SQL rule must:

- set `type: sql`
- filter on `'${DELIVERY_ID}'::uuid`, replaced by gate with id of delivery under check
- reference tables as `"${schema}".table`, replaced by Data Contract CLI with server schema

load_contract() rejects a contract that is not active, does not declare exactly one named server, misses or repeats a required rule id, has a query rule without `type: sql` or has a SQL rule without ${DELIVERY_ID}. decision() also requires each report to carry the contract's id and version. Check a changed contract locally:

```bash
make ENV_FILE=local.env contract-check
```

The contract declares exactly one server. Its connection values come from TARGET_DB_\* environment variables. Credentials come from DATACONTRACT_POSTGRES_USERNAME and DATACONTRACT_POSTGRES_PASSWORD, set to reader role (TARGET_READER_USER) in validator Secret.

## Fingerprints

![Digests and questions they answer](figure-7-fingerprints.svg)

| Digest | Built from | Decides |
|---|---|---|
| Input digest | SHA 256 over sorted per row hashes of month's contracted source columns | whether source data changed since month's latest delivery |
| Contract fingerprint | parsed contract configuration without contract and rule names and contract, model and rule descriptions | part of execution digest |
| Execution digest | contract fingerprint, Data Contract CLI version, functions in target tpch and gate schemas, staged column types | whether covered validation inputs changed |

In a valid active contract, a change to any covered field changes execution digest. The next new request then stages and checks a new delivery, and a retry of an earlier request is refused.

| Change | Effect on next run |
|---|---|
| Rule name or description | No new delivery. Existing deliveries and replays stay valid. |
| Rule SQL, threshold, new rule | Execution digest changes. Next run creates and validates new delivery. Replaying old request is refused. |
| Shared SQL function or datacontract-cli version | Same as rule change, both are part of execution digest. |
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

Rules that fail on held deliveries should have matching diagnostics. [sql/violations.sql](../sql/violations.sql) produces the evidence stored for held deliveries and currently explains order-charge-match failures.

## What the contract does not solve

| Risk | Protection today | Remaining limit |
|---|---|---|
| Duplicated arithmetic | shared tpch.line_item_total_amount() used by checks and diagnostics | joins, delivery scope, grouping and mismatch condition still written twice |
| Reusing obsolete validation | execution digest | covered changes detected, semantic correctness unchecked |
| Misleading diagnostics | SQL counts, bounded examples, stored query digest | query digest identifies implementation only, agreement with rule unchecked |
| Invalid business definition | review and scenario tests | consistent but incorrect formula can still pass |
| Missing or stale input | nonempty and order-charge-match | missing individual orders, stale source and offsetting line errors undetected, as contract limitations field states |

The shared function removed one layer of duplication. Rule structure is still maintained twice, in the contract and in [sql/violations.sql](../sql/violations.sql).
