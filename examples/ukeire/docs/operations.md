# Operations

## Held delivery

validate_delivery fails with exit code 3 and the termination message `Contract held for <month>. Delivery <id>. Publication unchanged. See task logs for evidence.` Readers keep the previously published delivery.

1. Read evidence in task log or query delivery.evidence through Postgres port forward described in [Running](running.md#inspecting-results): failed rules, failed order count and example orders with declared and calculated totals, discrepancy and missing lines flag. If evidence_available is false, inspect delivery.report for rule results.
2. Fix data upstream. The gate never edits a delivery.
3. Start a new DAG run. Changed source data stages a new delivery.

Clearing tasks of the failed run returns the same held delivery. A new run over unchanged source data also returns it. The held delivery is still the latest one for that month.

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

If initialization SQL under sql/ changed, run `make ENV_FILE=local.env image image-load` before resetting. Target initialization reads these files from the application image.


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
