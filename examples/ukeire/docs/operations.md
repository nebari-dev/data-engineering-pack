# Operations

## Quick triage

| Symptom / Exit code | Status | Action |
|---|---|---|
| `validate_delivery` fails (exit `3`) | `held` | Inspect evidence below, fix source upstream, trigger a new DAG run |
| `validate_delivery` logs `pending` (exit `1`) | `pending` | Inspect the stored report, fix the cause, then clear `validate_delivery` in the same run |
| `publish_delivery` exits `0` with `stale` | `stale` | None — a newer delivery is already published |
| `Registered delivery uses different executable contract` | Refused replay | Contract, gate functions, column types, or `datacontract-cli` changed; trigger a new DAG run |

For other failures, start with task logs. See [Statuses](how-it-works.md#statuses) for state transitions.

## Held delivery

Task logs identify the failed rule and held delivery ID while readers keep seeing the prior publication:

```text
Contract held for 1995-09: contract=contracts/orders.yaml rules=order-charge-match. 1 of 176 orders violate order-charge-match. Example order 1575. Publication unchanged. Delivery <delivery id>.
```

1. Check the failed rule in `contracts/orders.yaml`.
2. Connect to PostgreSQL ([Inspecting results](running.md#inspecting-results)) and inspect `evidence` (or `report` if `evidence_available` is `false`):

   ```sql
   SELECT jsonb_pretty(evidence) FROM delivery WHERE delivery_id = '<delivery id>';
   ```

3. If the contract changed since validation, read the rule definition captured at validation time:

   ```sql
   SELECT check_result ->> 'qualityId' AS rule, check_result ->> 'qualityDefinition' AS definition
   FROM delivery, jsonb_array_elements(report -> 'checks') AS check_result
   WHERE delivery_id = '<delivery id>' AND check_result ->> 'result' = 'failed';
   ```

4. Fix source data upstream (deliveries are immutable) and trigger a new DAG run. Clearing the failed run or rerunning unchanged data returns the same `held` delivery.

## Identity rotation

Keep `ukeire_airflow_instance_id` constant while retrying runs. If a fresh Airflow metadata DB connects to an existing Ukeire target database, assign a new UUID *before* triggering runs so reused run IDs cannot bind to old deliveries.

## Changes needing store reset

For the demo Kubernetes PostgreSQL store, `make store-init` runs once and `make store-up` refuses changes to existing credentials or database settings. Reset only a disposable demo store (keeping `UKEIRE_SOURCE_REVISION` matched to GitSync):

1. Let active runs finish, then pause `ukeire_orders`.
2. Delete and reinitialize (wipes deliveries and publications; keeps Airflow Connections and Variables):

   ```bash
   make store-delete CONFIRM_STORE_DELETE='<context>:<store-namespace>'
   make store-up
   make store-init
   ```

3. Update [Airflow Connections](running.md#3-configure-airflow) if credentials changed, then unpause the DAG.
