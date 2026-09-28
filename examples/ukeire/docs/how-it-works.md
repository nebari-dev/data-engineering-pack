# How it works

## Source data

![Source tables read by the gate](figure-2-source.svg)

The source holds customer orders. An order is one customer purchase, and an order line is one item entry within that order. The database enforces keys, the reference from each line to its order, required values and allowed ranges. None of those constraints checks that an order's stored total agrees with its lines. The contract checks that agreement in rule order-charge-match of [contracts/orders.yaml](../contracts/orders.yaml):

```text
line amount = trunc(trunc(extended_price × (1 − discount), 2) × (1 + tax), 2)
order total must equal sum of its line amounts
```

extended_price is the total price of the order line before discount and tax. Both truncations follow TPC H 3.0.1, section 3.3.2.1. Contract SQL holds the reconciliation formula. Source correction supplies its declared total independently. A reporting month selects orders by order_date and includes every line of those orders.

## Delivery path

![Source, deliveries, contract check and readers](figure-3-data-path.svg)

Source rows never reach readers directly. Every run produces or reuses a **delivery**: a sealed copy of one reporting month in staged tables. A per month **publication pointer** names the delivery readers see. Readers query two views that join staged rows to that pointer.

## Request

DAG ukeire_orders defines three tasks, prepare_delivery, validate_delivery and publish_delivery, in namespace ukeire. Each executed task attempt runs in its own pod, and publish runs only after validation succeeds. Each task starts the application image with one command and the same request:

```json
{"reporting_month": "1995-09", "airflow_instance_id": "<uuid>", "request_key": "[\"ukeire_orders\", \"<run_id>\"]"}
```

airflow_instance_id comes from Airflow Variable ukeire_airflow_instance_id, created by `make dag-deploy`. Instance id, request key and month identify one request. Table delivery_request binds each request to exactly one delivery. Retries of the same run return that binding even after source data changes.

## Phases

![One request, three phases, one delivery](figure-4-monthly-run.svg)

| Term in figure | Meaning |
|---|---|
| latest | most recently registered delivery for month, whatever its status, rerun over unchanged faulty data returns same held delivery |
| newer | registered later, each delivery gets increasing number at registration, and pointer only moves to higher number |
| view unchanged | readers keep previous delivery, or see nothing if month was never published |
| final statuses | held, published and stale never change, replaced delivery keeps status published while pointer names newer one |
| PG lock | PostgreSQL advisory lock on gate schema, held by each task for its phase, see [PostgreSQL lock](#postgresql-lock) |

### Prepare

prepare_delivery binds the request to a delivery.

1. Compute execution digest from contract rules, datacontract-cli version, gate functions and staged column types.
2. If the request is already bound, return its delivery. Refuse when execution digest differs from the one the delivery was registered with.
3. Otherwise open one repeatable read transaction on the source. Hash the month's contracted rows into input digest.
4. If the month's latest delivery has the same input and execution digests, bind to it and copy nothing. Latest means the most recently registered delivery for the month, whatever its status.
5. Otherwise copy orders dated in the month and their line items from the same source snapshot, register a new delivery and bind to it. Staging, registration and binding commit together.

### Validate

validate_delivery evaluates pending deliveries. Recorded pass and hold decisions are retained on replay. Incomplete reports leave delivery pending for another attempt.

1. A delivery with any status other than pending returns its stored status without running rules.
2. For a pending delivery, Data Contract CLI runs the contract's quality rules as reader role, scoped to that delivery id.
3. The report becomes a decision: validated when every rule passed, held when any rule failed, pending when the report is incomplete or does not match the contract.
4. A held decision retains the validation report and failed rule ids. When diagnostics are available, it also retains checked and failed order counts and up to 10 example orders with declared and calculated totals, discrepancy and missing lines flag.
5. Validator role records the decision through record_decision(), which accepts changes only from pending.

Held exits with code 3 and writes a termination message. Pending exits with code 1. An exception from Data Contract CLI fails the task without recording a decision, and the delivery stays pending. The task has no automatic retries.

### Publish

publish_delivery acts only on a validated delivery. Anything else returns without change.

publish_delivery() runs in one transaction. It moves the month's pointer only when the delivery's observation sequence is greater than the published one, then marks the delivery published, otherwise stale. Observation sequence is assigned at registration. Newer means registered later. Source timestamps play no part. A newer held delivery never blocks an older valid one, and a delayed older delivery never replaces a newer published one.

## Statuses

| Status | Meaning | Readers see it |
|---|---|---|
| pending | registered, no usable decision yet | no |
| validated | every rule passed, publication pending | no |
| held | rule failed, evidence stored | no |
| published | pointer names it, or named it before a newer delivery replaced it | only while pointer names it |
| stale | passed, newer delivery already published | no |

## Integrity

- A trigger rejects changes to staged rows of a registered delivery.
- A deferred foreign key rejects staged rows whose delivery is not registered by commit.
- Registration rejects staged orders outside the reporting month.
- Statement and lock waits are bounded by DB_STATEMENT_TIMEOUT_MS and DB_LOCK_TIMEOUT_MS.

## PostgreSQL lock

Each task holds one PostgreSQL advisory lock on the gate schema for its phase. Airflow's own locks and run limits are separate.

- **Why:** prepare takes the lock before it opens its source transaction. Deliveries of a month then get their numbers in the order their source was observed. Fingerprint and copy are separate queries in that one repeatable read transaction, and both see the same source snapshot. Source writers never take the lock. The snapshot keeps fingerprint and copy consistent against them.
- **Cost:** little today. Airflow already runs one DAG run at a time. The lock matters for work outside that limit, such as a second Airflow instance or direct calls. It serializes all months, and per month ordering would be enough. A wait longer than DB_LOCK_TIMEOUT_MS fails the task.
- **Not covered:** only gate tasks take the lock, and each releases it when its phase ends. Direct SQL ignores it. Publication transaction protects the pointer on its own.

## Lineage

Tasks attempt OpenLineage events to Marquez: START, then COMPLETE or FAIL. Prepare reports source inputs only when it read the source and staged outputs only when it created a delivery. Publish reports accepted views as outputs only when the pointer moved. Dataset nodes identify tables and views, with delivery identity in run parameters. Event failures are logged and ignored. Publication works without Marquez.
