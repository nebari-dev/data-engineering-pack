# Deploying and running

Ukeire is an opt-in example with Celery workers and a dedicated PostgreSQL store in Kubernetes.

See [Development](development.md#local-postgresql-integration-tests) for Docker tests and [Adoption](adopting.md#moving-from-the-demo-store-to-production) for external PostgreSQL.

Reuse an Airflow installation with [trusted DAG authors](permissions.md#trust-boundaries) if you can switch its DAG source to Ukeire for the demo.

If other DAGs must keep running, install DE Pack in a separate namespace for this walkthrough. Set distinct hostnames for `nebariapp.airflow.hostname`, `nebariapp.marquez.hostname` and `nebariapp.marquezApi.hostname`. With Argo CD, use a separate Application.

## 1. Enable DAG delivery

Save your current GitSync settings. These overrides replace the DAG source. Apply them in Helm or Argo CD after [configuring Airflow](#3-configure-airflow).

```yaml
airflow:
  dags:
    gitSync:
      enabled: true
      repo: <git-repository-url>
      branch: <commit-sha>
      ref: <commit-sha>
      subPath: examples/ukeire/dags
      credentialsSecret: ""   # set to a K8s Secret name in the Airflow namespace for private repos
```

Set `branch` and `ref` to the same commit available to both GitSync and your local checkout. Before switching commits, let queued and active runs finish, then pause `ukeire_orders`.

## 2. Provision PostgreSQL

Run from `examples/ukeire` with Bash, GNU Make, Git, Python 3 and `kubectl`. Store initialization and Airflow workers need access to PostgreSQL and a Python package index. Workers require Python 3.12 or newer and `uv`.

```bash
export KUBE_CONTEXT='<your-kube-context>'
test -f local.env || (umask 077 && cp example.env local.env)
```

Make loads `local.env` when present and uses [example.env](../example.env) for defaults. Set `ENV_FILE` to select another file.

- Set distinct passwords for the store administrator and four [login roles](permissions.md#tasks-and-roles). Set `UKEIRE_SOURCE_REVISION` to the same commit as GitSync.
- Set `AIRFLOW_NAMESPACE` to the DE Pack namespace and keep `STORE_NAMESPACE` separate. Use a fresh `ukeire-<suffix>` to preserve an existing store.

Start and initialize the demo store:

```bash
make store-up
make store-init
```

## 3. Configure Airflow

Generate a UUID once per Airflow installation and save it as `UKEIRE_INSTANCE_ID` in `local.env`. Reuse it across retries and upgrades. See [Identity rotation](operations.md#identity-rotation) when replacing Airflow metadata.

```bash
python3 -c 'import uuid; print(uuid.uuid4())'
```

### Kubernetes Secret

Once `AIRFLOW_NAMESPACE` exists, run `make airflow-secret` to create `ukeire-airflow` there from `ukeire-roles` and `ukeire-settings`. It refuses to overwrite different settings.

Apply [worker values](../deploy/airflow/values.yaml) alongside [GitSync settings](#1-enable-dag-delivery). If you already set `airflow.workers.celery.env`, append the five entries to your existing list instead of loading the file.

- With Helm, add `-f examples/ukeire/deploy/airflow/values.yaml` from repository root.
- With Argo CD, append `examples/ukeire/deploy/airflow/values.yaml` to `spec.source.helm.valueFiles`.

Only Celery workers receive these four Connections and one Variable. They stay out of Airflow UI.

### Manual setup

1. Under **Admin → Connections**, create four PostgreSQL Connections using credentials from `local.env`. Use host `ukeire-store.<STORE_NAMESPACE>.svc` and port `5432`. `ukeire_publisher` and `ukeire_validator` also accept `connect_timeout` and `options` in **Extra**.

   | Connection ID | Role | Database | Extra |
   |---|---|---|---|
   | `ukeire_source` | Source reader | `SOURCE_DB_NAME` | `{"schema": "tpch_current"}` |
   | `ukeire_publisher` | Publisher | `TARGET_DB_NAME` | `{"schema": "<TARGET_DB_SCHEMA>"}` |
   | `ukeire_validator` | Validator | `TARGET_DB_NAME` | `{"schema": "<TARGET_DB_SCHEMA>"}` |
   | `ukeire_reader` | Validation reader | `TARGET_DB_NAME` | Empty |

2. Under **Admin → Variables**, set `ukeire_airflow_instance_id` to `UKEIRE_INSTANCE_ID`.

![Ukeire on DE Pack](figure-8-deployment.svg)

## 4. Run Ukeire in Airflow

With a fresh store, unpause `ukeire_orders`. For each step in the [demo scenario](#demo-scenario), apply any listed source change, then trigger the DAG with `reporting_month: 1995-09` and wait for it to finish.

## Demo scenario

![Four runs of one reporting month](figure-1-readers.svg)

| Run | Source change before trigger | Expected outcome | Order `1575` visible total |
|---|---|---|---|
| 1. Original month | None | First delivery published | `238537.34` |
| 2. Partial correction | `make source-apply-total-change` | Held (`1` of `176` orders fails); readers unchanged | `238537.34` |
| 3. Full correction | `make source-apply-line-change` | Corrected delivery published | `237999.69` |
| 4. Replay | None | Same `delivery_id` reused; no rows copied | `237999.69` |

## Inspecting results

- **Airflow & Marquez:** Check `validate_delivery` logs on Run 2 for [hold evidence](operations.md#held-delivery), compare `delivery_id` on Runs 3–4, and optionally view `orders.prepare/validate/publish` in Marquez namespace `ukeire`.
- **PostgreSQL.** Forward the port with `make store-port-forward` and connect to `127.0.0.1:<STORE_LOCAL_PORT>` using `TARGET_READER_USER` and `TARGET_READER_PASSWORD` on `TARGET_DB_NAME`. Set `search_path` to `TARGET_DB_SCHEMA`.

```sql
SELECT observation_sequence, delivery_id, to_char(reporting_month, 'YYYY-MM') AS month, status
FROM delivery ORDER BY observation_sequence;

SELECT to_char(reporting_month, 'YYYY-MM') AS month, delivery_id, observation_sequence
FROM publication;

SELECT jsonb_pretty(evidence) FROM delivery WHERE status = 'held';

SELECT order_key, declared_total FROM accepted_order WHERE order_key = 1575;
```

## Reset and teardown

- `make source-reset` restores the demo source rows while keeping delivery history.
- For a full wipe of the demo Kubernetes store, see [Changes needing store reset](operations.md#changes-needing-store-reset).

### Retire Ukeire

1. Let queued and active runs finish, then pause `ukeire_orders`.
2. Restore your previous GitSync settings and remove Ukeire worker values. Wait for Airflow to finish rolling out.
3. Delete `ukeire-airflow` from `AIRFLOW_NAMESPACE` if unused. For [manual setup](#manual-setup), delete the four Ukeire Connections and `ukeire_airflow_instance_id` from Airflow.

### Delete demo store

1. If you no longer need the demo data, run `make store-delete CONFIRM_STORE_DELETE='<context>:<store-namespace>'` from `examples/ukeire`. This removes the store and its volume claim. The namespace remains.
2. If nothing else uses the store namespace, you can remove it with `kubectl --context '<context>' delete namespace '<store-namespace>'`.
