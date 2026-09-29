# How it works

## Source data

![Source tables read by the gate](figure-2-source.svg)

The source holds customer orders. An order is one customer purchase, and an order line is one item entry within that order. The database enforces keys, the reference from each line to its order, required values and allowed ranges. None of those constraints checks that an order's stored total agrees with its lines. The contract checks that agreement in rule order-charge-match of [contracts/orders.yaml](../contracts/orders.yaml):

```text
line amount = trunc(trunc(extended_price × (1 − discount), 2) × (1 + tax), 2)
order total must equal sum of its line amounts
```

extended_price is the total price of the order line before discount and tax. Both truncations follow [TPC H 3.0.1, section 3.3.2.1](https://www.tpc.org/tpc_documents_current_versions/pdf/tpc-h_v3.0.1.pdf). Contract SQL holds the reconciliation formula. Source correction supplies its declared total independently. A reporting month selects orders by order_date and includes every line of those orders.

## Delivery path

![Source, deliveries, contract check and readers](figure-3-data-path.svg)

Source rows never reach readers directly. Every run produces or reuses a **delivery**: a sealed copy of one reporting month in staged tables. A per month **publication pointer** names the delivery readers see. Readers query two views that join staged rows to that pointer.

## Request

DAG ukeire_orders defines three tasks: prepare_delivery, validate_delivery and publish_delivery. Airflow hosts DAG, while each executed task attempt runs in its own pod in configured STORE_NAMESPACE. Publish runs only after validation succeeds. Each task starts the application image with one command and the same request:

```json
{"reporting_month": "1995-09", "airflow_instance_id": "<uuid>", "request_key": "[\"ukeire_orders\", \"<run_id>\"]"}
```

airflow_instance_id comes from Airflow Variable ukeire_airflow_instance_id, created by `make dag-deploy`. Instance id, request key and month identify one request. Table delivery_request binds each request to exactly one delivery. Retries of the same run return that binding even after source data changes.

## Phases

![One request, three phases, one delivery](figure-4-monthly-run.svg)

| Term in figure | Meaning |
|---|---|
| latest | most recently registered delivery for month, whatever its status |
| newer | registered later, each delivery gets increasing number at registration, and pointer only moves to higher number |
| view unchanged | readers keep previous delivery, or see nothing if month was never published |
| PG lock | PostgreSQL advisory lock on gate schema, held by each task for its phase, see [PostgreSQL lock](#postgresql-lock) |

### Prepare

prepare_delivery binds the request to a delivery.

1. Compute execution digest from contract rules, datacontract-cli version, gate functions and staged column types.
2. If the request is already bound, return its delivery. Refuse when execution digest differs from the one the delivery was registered with.
3. Otherwise open one repeatable read transaction on the source. Hash the month's contracted rows into input digest.
4. If the month's latest delivery has the same input and execution digests, bind to it and copy nothing.
5. Otherwise copy orders dated in the month and their line items from the same source snapshot, register a new delivery and bind to it. Staging, registration and binding commit together.

### Validate

validate_delivery evaluates pending deliveries.

1. A delivery with any status other than pending returns its stored status without running rules.
2. For a pending delivery, Data Contract CLI runs the contract's quality rules as reader role, scoped to that delivery id.
3. The report becomes a decision: validated when every rule passed, held when any rule failed, pending when the report is incomplete, contains a check that neither passed nor failed, or does not match the contract.
4. A held decision stores evidence next to the report, described in [Held diagnostics](data-contract.md#held-diagnostics).
5. Validator role records the decision through record_decision(), which accepts changes only from pending.

Execution errors inside Data Contract CLI may appear as report checks, which make the decision pending. The delivery stays pending with that report stored. An exception that escapes validation fails the task. If the task fails before the decision transaction commits, no new report is recorded, and the delivery keeps its status and any earlier report. A connection lost during that commit leaves the outcome unknown to the task, and the next attempt either returns the recorded decision or validates again. The task has no automatic retries. A held decision also writes a termination message, shown in [Operations](operations.md#held-delivery).

### Publish

publish_delivery acts on a validated delivery with a passed report. It moves the month's pointer when the month has no publication or the delivery's observation sequence is higher, and marks the delivery published. When the sequence is not higher, it marks the delivery stale and leaves the pointer. The database function rejects a delivery without a passed report. Pointer and status change in one transaction. DAG reaches publish only after validation succeeds.

Registration assigns observation sequence, and source timestamps do not order publication. A newer held delivery never blocks an older valid one.

## Statuses

| Status | Meaning | Readers see it | When a task meets it | Exit when task returns it |
|---|---|---|---|---|
| pending | registered, no usable decision yet | no | validate runs rules and records a new decision | 1 |
| validated | every rule passed, publication pending | no | publish moves pointer or marks stale | 0 |
| held | rule failed, evidence stored | no | validate returns stored decision without rerunning rules | 3 |
| published | pointer names it, or named it before a newer delivery replaced it | only while pointer names it | returns without moving pointer | 0 |
| stale | passed, newer delivery already published | no | returns without moving pointer | 0 |

Exit codes apply to validate_delivery and publish_delivery and follow the status the task returns. A pending delivery validated in the same attempt exits 0 when it becomes validated and 3 when it becomes held. prepare_delivery exits 0 whatever the status of its bound delivery.

Held, published and stale are final. A replaced delivery keeps status published while publication pointer names a newer one.

## PostgreSQL lock

Each task holds one PostgreSQL advisory lock on the gate schema for its phase. Airflow's own locks and run limits are separate.

- **Why:** prepare takes the lock before it opens its source transaction. Deliveries of a month then get their numbers in the order their source was observed. Fingerprint and copy are separate queries in that one repeatable read transaction, and both see the same source snapshot. Source writers never take the lock. The snapshot keeps fingerprint and copy consistent against them.
- **Cost:** little today. Airflow already runs one DAG run at a time. The lock matters for work outside that limit, such as a second Airflow instance or direct calls. It serializes all months, and per month ordering would be enough. A wait longer than DB_LOCK_TIMEOUT_MS fails the task.
- **Not covered:** only gate tasks take the lock, and each releases it when its phase ends. Direct SQL ignores it. Publication transaction protects the pointer on its own.

## Lineage

Tasks attempt OpenLineage events to Marquez: START, then COMPLETE or FAIL. Prepare reports source inputs only when it read the source and staged outputs only when it created a delivery. Publish reports accepted views as outputs only when the pointer moved. Dataset nodes identify tables and views, with delivery identity in run parameters. Event failures are logged and ignored. Publication works without Marquez.
