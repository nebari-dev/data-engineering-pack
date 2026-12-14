# Running demo

Start with a dedicated DE Pack deployment using Celery workers. GitSync changes DAG discovery for the entire deployment. Use trusted DAG authors who may access Airflow Connections.

## DAG delivery

Apply these overrides to DE Pack deployment values. Choose a commit available both to GitSync and in your local checkout. For private Git repositories, set `credentialsSecret` to the name of your Git credentials Secret in Airflow namespace.

```yaml
airflow:
  connections:
    enabled: false
  dags:
    gitSync:
      enabled: true
      repo: <git-repository-url>
      ref: <commit-sha>
      subPath: examples/ukeire/dags
      credentialsSecret: ""
```

This setup uses Connections from Airflow UI. GitSync delivers DAG, Python source, SQL and contract together. Let queued and running requests finish, then pause `ukeire_orders` before changing revisions.

## Local demo store

Run from `examples/ukeire` with Bash, GNU Make, Git and kubectl. Store initialization uses the deployed worker image by default. Set `STORE_INIT_IMAGE` to initialize without Airflow. Both paths require Python 3.12 or newer, uv and access to a Python package index. Workers also need network access to PostgreSQL.

```bash
export KUBE_CONTEXT='<local-context>'
test -f local.env || (umask 077 && cp example.env local.env)
```

Set distinct passwords for store administrator and four [login roles](permissions.md#names-in-code) in `local.env`. Match `AIRFLOW_NAMESPACE` and `AIRFLOW_RELEASE` to DE Pack. To preserve existing data, choose a fresh `STORE_NAMESPACE` named `ukeire-<suffix>`. Set `UKEIRE_SOURCE_REVISION` to GitSync commit. Initialization reads committed files only.

```bash
make ENV_FILE=local.env store-up
make ENV_FILE=local.env store-init
```

## Airflow setup

Open Airflow from Nebari. Under **Admin → Connections**, add four PostgreSQL Connections using credentials from `local.env`. For source and target, use service DNS names reachable from workers, for example `<SOURCE_DB_HOST>.<STORE_NAMESPACE>.svc`. Use matching port and database name. Enter PostgreSQL schema in **Extra** for source, publisher and validator. Publisher and validator also accept `connect_timeout` and `options` in **Extra**.

| Connection ID | Login | Database | Extra |
|---|---|---|---|
| `ukeire_source` | Source reader | `SOURCE_DB_NAME` | `{"schema": "<SOURCE_DB_SCHEMA>"}` |
| `ukeire_publisher` | Publisher | `TARGET_DB_NAME` | `{"schema": "<TARGET_DB_SCHEMA>"}` |
| `ukeire_validator` | Validator | `TARGET_DB_NAME` | `{"schema": "<TARGET_DB_SCHEMA>"}` |
| `ukeire_reader` | Validation reader | `TARGET_DB_NAME` | Empty |

Under **Admin → Variables**, set `ukeire_airflow_instance_id` once per Airflow installation. Generate a UUID with `python3 -c 'import uuid; print(uuid.uuid4())'`. Preserve it across runs, retries and upgrades. See [identity rotation](operations.md#identity-rotation) when replacing Airflow metadata.

![Ukeire on DE Pack](figure-8-deployment.svg)

## Demo scenario

![Four runs of one reporting month](figure-1-readers.svg)

Unpause `ukeire_orders`. For each row, apply the source change first, then select **Trigger** in Airflow with `reporting_month` set to `1995-09`. Wait for each run to finish before changing source data. Start with a fresh store.

| Run | Source change before trigger | Expected result | Total visible for order 1575 |
|---|---|---|---|
| Original month | None | First delivery published | 238537.34 |
| Partial correction | `make ENV_FILE=local.env source-apply-total-change` | Validation fails for 1 of 176 orders. Publication stays unchanged | 238537.34 |
| Full correction | `make ENV_FILE=local.env source-apply-line-change` | Corrected delivery published | 237999.69 |
| Replay | None | Same delivery ID reused | 237999.69 |

## Inspecting results

Open `validate_delivery` logs for [hold evidence](operations.md#held-delivery). Compare `delivery_id` in corrected and replay runs. With OpenLineage enabled, open Marquez from Nebari and check `orders.prepare`, `orders.validate` and `orders.publish` in namespace `ukeire`. Match parent run to Airflow task. Held runs skip publication.

```bash
make ENV_FILE=local.env store-port-forward
```

Connect to `127.0.0.1:<STORE_LOCAL_PORT>` using `TARGET_READER_USER`, `TARGET_READER_PASSWORD` and `TARGET_DB_NAME`. Set search path to `TARGET_DB_SCHEMA`. Check accepted rows after each run.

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

## Reset and teardown

`make ENV_FILE=local.env source-reset` restores original source rows and keeps delivery history. For a clean replay, follow [store reset](operations.md#changes-needing-store-reset). Store teardown leaves Airflow and Marquez metadata intact. When retiring Ukeire, remove its Connections and Variable from Airflow after disabling DAG delivery.
