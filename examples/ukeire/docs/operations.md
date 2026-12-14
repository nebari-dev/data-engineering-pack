# Operations

## Held delivery

Validation command exits with code 3. Airflow marks `validate_delivery` as failed. Task logs show which rule failed and which delivery remains on hold.

```text
Contract held for 1995-09: contract=contracts/orders.yaml rules=order-charge-match. 1 of 176 orders violate order-charge-match. Example order 1575. Publication unchanged. Delivery <delivery id>.
```

Readers keep previously published delivery.

1. Find each rule from `rules=` in named contract file, for example `id: order-charge-match` in contracts/orders.yaml.
2. Query evidence of delivery named in message through Postgres port forward described in [Running](running.md#inspecting-results):

   ```sql
   SELECT jsonb_pretty(evidence) FROM delivery WHERE delivery_id = '<delivery id>';
   ```

   Evidence fields are described in [Held diagnostics](data-contract.md#held-diagnostics). If evidence_available is false, inspect delivery.report for rule results.
3. If the contract changed after validation, read rule definitions recorded by Data Contract CLI at validation time:

   ```sql
   SELECT check_result ->> 'qualityId' AS rule, check_result ->> 'qualityDefinition' AS definition
   FROM delivery, jsonb_array_elements(report -> 'checks') AS check_result
   WHERE delivery_id = '<delivery id>' AND check_result ->> 'result' = 'failed';
   ```

4. Fix data upstream. The gate never edits a delivery.
5. Start a new DAG run. Changed source data stages a new delivery.

Clearing tasks of the failed run, or a new run over unchanged source data, returns the same held delivery.

## Pending delivery

Validation command exits with code 1 and status pending. Data Contract CLI report was incomplete or did not match the contract, for example a missing check or a check that ended in error.

Fix the cause, then clear validate_delivery in the same run. The task has no automatic retries. A pending delivery runs its rules again. A new run over unchanged data resumes the same pending delivery.

## Stale delivery

publish_delivery succeeds with status stale when a newer delivery for the month is already published. No action needed.

## Refused replay

prepare_delivery, validate_delivery or publish_delivery fails with `Registered delivery uses different executable contract` when rules, functions, column types or datacontract-cli version changed after the run bound its delivery. Start a new DAG run.

## Identity rotation

Keep `ukeire_airflow_instance_id` stable while retrying existing runs. If a new Airflow metadata database starts with existing Ukeire history, assign a fresh UUID before triggering any runs. This prevents reused run IDs from binding to earlier deliveries.

## Changes needing store reset

`make store-init` runs once per store. `make store-up` refuses changes to existing credentials and database settings. Reset only a disposable store when changing those settings or initialization SQL. Match `UKEIRE_SOURCE_REVISION` to GitSync commit.

Pause `ukeire_orders` after queued and running requests finish. Deletion removes all stored deliveries and publications. It keeps Airflow Connections and Variables.

```bash
make ENV_FILE=local.env store-delete CONFIRM_STORE_DELETE='<context>:<store-namespace>'
make ENV_FILE=local.env store-up
make ENV_FILE=local.env store-init
```

Update [Airflow Connections](running.md#airflow-setup) if credentials changed. Unpause DAG after initialization.
