# Running demo

Use an existing DE Pack release with Celery workers and GitSync. Worker image must include Python 3.12 or newer and uv. Workers need access to Git source, a Python package index and the demo databases. Run commands from `examples/ukeire` with `KUBE_CONTEXT` set to your local context.

## DAG delivery

Set `airflow.dags.gitSync` in DE Pack deployment values:

```yaml
airflow:
  dags:
    gitSync:
      enabled: true
      repo: <git-repository-url>
      ref: <commit-sha>
      subPath: examples/ukeire/dags
```

Use your deployment's Git credentials when required. Pause Ukeire and wait for active runs before changing the revision. GitSync delivers DAG, Python source, SQL and contract from the same checkout. Workers install locked dependencies into a local virtual environment.

## Demo database

Use separate source and target databases with Ukeire's roles and schema. For a disposable local store, set credentials in `local.env` and match `AIRFLOW_NAMESPACE` and `AIRFLOW_RELEASE` to the installed pack.

```bash
make ENV_FILE=local.env store-up
make ENV_FILE=local.env store-init UKEIRE_SOURCE_REVISION='<commit-sha>'
```

Use the DE Pack commit containing the source used by GitSync. The commit must exist in the local checkout. For local validation from current checkout, omit `UKEIRE_SOURCE_REVISION` to use `HEAD`. Initialization uses the deployed worker image and needs access to a Python package index.

Create PostgreSQL Connections in Airflow. Use the Kubernetes service DNS name reachable from workers when using the bundled store. Set Airflow Connection **Schema** to the database name. For source, publisher and validator, put the PostgreSQL schema in **Extra** as `{"schema": "<postgres-schema>"}`.

| Connection | Login | Database |
|---|---|---|
| `ukeire_source` | Source reader | Source |
| `ukeire_publisher` | Publisher | Target |
| `ukeire_validator` | Validator | Target |
| `ukeire_reader` | Validation reader | Target |

Publisher and validator settings may include `connect_timeout` and `options` in **Extra**. All target Connections must point at the same database. Use DE Pack's OpenLineage HTTP transport for Marquez. `make airflow-run` creates Airflow instance identity on first use. Before triggering directly in Airflow, set Variable `ukeire_airflow_instance_id` to a UUID and keep it stable for this installation.

![Ukeire on DE Pack](figure-8-deployment.svg)

## Demo scenario

![Four runs of one reporting month](figure-1-readers.svg)

The source holds generated orders. Reporting month 1995-09 has 176 orders. A prepared late correction changes line discounts on order 1575. The scenario applies that correction in two halves and runs DAG after each change. The partial step is a controlled simulation of an inconsistent upstream update.

Wait for each run to finish before the next command. DAG allows one active run, and a queued run observes whatever source state exists when it starts.

| Step | Commands | Expected result |
|---|---|---|
| 1 Original month | `make ENV_FILE=local.env airflow-run` | delivery 1 validated and published |
| 2 Partial correction | `make ENV_FILE=local.env source-apply-total-change` then `make ENV_FILE=local.env airflow-run` | order total changed, line discounts unchanged, delivery 2 held, validate_delivery fails with exit code 3, readers still see delivery 1 |
| 3 Full correction | `make ENV_FILE=local.env source-apply-line-change` then `make ENV_FILE=local.env airflow-run` | lines match totals again, delivery 3 published and replaces delivery 1 |
| 4 Same data | `make ENV_FILE=local.env airflow-run` | delivery 3 reused, nothing copied, publication unchanged |

`make ENV_FILE=local.env airflow-run REPORTING_MONTH=1995-10` runs another month. `make ENV_FILE=local.env source-reset` restores original source rows. Existing deliveries and publication pointers remain. Reset store to repeat scenario with fresh history.

## Inspecting results

```bash
make ENV_FILE=local.env port-forwards
```

| Service | Address |
|---|---|
| Airflow UI | `http://127.0.0.1:<AIRFLOW_LOCAL_PORT>` |
| Marquez UI | `http://127.0.0.1:<MARQUEZ_LOCAL_PORT>` |
| Marquez API | `http://127.0.0.1:<MARQUEZ_API_LOCAL_PORT>` |
| Postgres | `127.0.0.1:<STORE_LOCAL_PORT>` |

Port settings live in deploy/ports.mk.

With Postgres port forward active, connect using `TARGET_READER_USER`, `TARGET_READER_PASSWORD` and `TARGET_DB_NAME` from selected environment file. Set search path to `TARGET_DB_SCHEMA`, then run:

```sql
SELECT observation_sequence, delivery_id, to_char(reporting_month, 'YYYY-MM') AS month, status
FROM delivery
ORDER BY observation_sequence;

SELECT to_char(reporting_month, 'YYYY-MM') AS month, delivery_id, observation_sequence
FROM publication;

SELECT jsonb_pretty(evidence) FROM delivery WHERE status = 'held';

SELECT order_key, declared_total
FROM accepted_order
WHERE order_key = 1575;
```

Readers query views accepted_order and accepted_lineitem in gate schema. Both views return rows of the published delivery only. Order 1575 keeps its original total during held run and changes after corrected run publishes.

Each task prints one JSON summary line in its Airflow log: delivery id, month, observation sequence, status and effects such as delivery_created, source_read or publication_changed. A held delivery also prints its evidence in task logs.

## Reset and teardown

| Goal | Command |
|---|---|
| Restore source data | `make ENV_FILE=local.env source-reset` |
| Delete store, data and Secrets | `make ENV_FILE=local.env store-delete CONFIRM_STORE_DELETE='<context>:<store-namespace>'` |
| Recreate store after deletion | `make ENV_FILE=local.env store-up store-init` |

Store data and Secrets live independently of Data Engineering Pack release. Deleting the store does not touch Airflow or Marquez metadata.
