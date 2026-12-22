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

Keep `ukeire_airflow_instance_id` constant while retrying runs. If a fresh Airflow metadata database connects to an existing Ukeire store, set a new `UKEIRE_INSTANCE_ID` and [refresh Airflow settings](#refresh-airflow-settings) before triggering runs. Reused run IDs could otherwise point to old deliveries.

## Refresh Airflow settings

Let queued and active runs finish, then pause `ukeire_orders`.

- For [Secret setup](running.md#kubernetes-secret), delete `ukeire-airflow` from `AIRFLOW_NAMESPACE`, run `make airflow-secret` and restart Celery workers.
- For [manual setup](running.md#manual-setup), update affected Connections or Variable in Airflow UI.

Unpause `ukeire_orders` once the new settings are in place.

## Changes needing store reset

For the demo Kubernetes PostgreSQL store, `make store-init` runs once and `make store-up` refuses changes to existing credentials or database settings. Reset only a disposable demo store (keeping `UKEIRE_SOURCE_REVISION` matched to GitSync):

1. Let queued and active runs finish, then pause `ukeire_orders`.
2. Delete and reinitialize (wipes deliveries and publications; keeps Airflow Connections and Variables):

   ```bash
   make store-delete CONFIRM_STORE_DELETE='<context>:<store-namespace>'
   make store-up
   make store-init
   ```

3. If credentials changed, [refresh Airflow settings](#refresh-airflow-settings). Otherwise, unpause `ukeire_orders`.
