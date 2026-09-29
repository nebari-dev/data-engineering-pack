# Operations

## Held delivery

validate_delivery fails with exit code 3. Airflow shows its termination message, for example:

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

validate_delivery fails with exit code 1 and status pending. Data Contract CLI report was incomplete or did not match the contract, for example a missing check or a check that ended in error.

Fix the cause, then clear validate_delivery in the same run. The task has no automatic retries. A pending delivery runs its rules again. A new run over unchanged data resumes the same pending delivery.

## Stale delivery

publish_delivery succeeds with status stale when a newer delivery for the month is already published. No action needed.

## Refused replay

prepare_delivery, validate_delivery or publish_delivery fails with `Registered delivery uses different executable contract` when rules, functions, column types or datacontract-cli version changed after the run bound its delivery. Start a new DAG run.

## Identity rotation

```bash
make ENV_FILE=local.env airflow-identity-rotate CONFIRM_IDENTITY_ROTATE=kind-ukeire
```

Rotation replaces Airflow Variable ukeire_airflow_instance_id with a new UUID and pauses DAG. It refuses while runs are queued or running. Later runs bind under the new identity and cannot collide with bindings from earlier run ids, for example after Airflow metadata database was recreated. `make airflow-run` unpauses DAG.

## Changes needing store reset

`make store-init` runs once per store. `make store-up` refuses Secrets that differ from current settings. Changed passwords, role names, database names or initialization SQL need a disposable store reset.

Changes to deploy/sql/generate_tpch_source.sql or deploy/sql/prepare_tpch_source.sql also require reset. Completed initialization Job does not rerun them. If target initialization SQL under sql/setup/ changed, run `make ENV_FILE=local.env image image-load` before resetting. Target initialization reads those files from the application image.

```bash
make ENV_FILE=local.env store-delete CONFIRM_STORE_DELETE=kind-ukeire:ukeire
make ENV_FILE=local.env store-up store-init dag-deploy
```

Reset removes every delivery and publication.

## Changes needing redeploy

| Change | Command |
|---|---|
| Application code or contract | `make ENV_FILE=local.env image image-load` |
| DAG file or APP_IMAGE setting | `make ENV_FILE=local.env dag-deploy` |
| Demo source data | `make ENV_FILE=local.env source-apply-total-change`, `make ENV_FILE=local.env source-apply-line-change`, `make ENV_FILE=local.env source-reset` |
