# Running demo

All commands run from examples/ukeire.

## Prerequisites

- Bash and GNU Make
- docker, kind, kubectl, helm, uv and python3 on PATH
- Docker daemon accessible through selected Docker context
- kind cluster named ukeire with context kind-ukeire
- Nebari operator deployed in that cluster

Deployment environments follow nebari-operator and DE Pack requirements. Local cluster bootstrap uses [nebari-operator development setup](https://github.com/nebari-dev/nebari-operator/tree/main/dev). Host networking and rootless Docker requirements follow that setup and kind. Ukeire additionally needs uv, host python3 and locked Python dependencies compatible with host OS and architecture. Selected container images must support cluster architecture.

```bash
cp example.env local.env   # then edit values to override
```

`make rebuild` creates the local kind cluster, deploys Nebari operator, then runs `make up`. It requires NEBARI_OPERATOR_DIR pointing at a nebari-operator checkout, Go compatible with that checkout's go.mod, and realpath. Command availability, Docker access and locked Python dependency installation are checked before deleting an existing cluster. Deletion requires explicit confirmation:

```bash
make ENV_FILE=local.env rebuild NEBARI_OPERATOR_DIR=/path/to/nebari-operator CONFIRM_CLUSTER_REBUILD=kind-ukeire
```

## Settings

Defaults live in example.env. Every command in these guides passes ENV_FILE=local.env. Make reads local.env first and fills remaining values from example.env, which lets local.env hold only overrides such as passwords.

Main groups:

| Settings | Purpose |
|---|---|
| SOURCE_DB_\*, TARGET_DB_\* | source and target connection, database names and schemas |
| TARGET_DB_OWNER_ROLE, TARGET_PUBLISHER_\*, TARGET_VALIDATOR_\*, TARGET_READER_\* | gate role names and passwords, see [Permissions](permissions.md) |
| STORE_ADMIN_\*, SOURCE_ADMIN_USER | store superuser, source administrator defaults to same login |
| AIRFLOW_LOCAL_PORT, MARQUEZ_LOCAL_PORT, MARQUEZ_API_LOCAL_PORT, STORE_LOCAL_PORT | local ports for port-forwards, defined in deploy/ports.mk |
| APP_IMAGE, PYTHON_VERSION, UV_VERSION, POSTGRES_IMAGE | image and tool versions |
| DB_STATEMENT_TIMEOUT_MS, DB_LOCK_TIMEOUT_MS, PGCONNECT_TIMEOUT | database time limits for task pods |
| DAG_DEPLOY_TIMEOUT, STORE_OPERATION_TIMEOUT | DAG verification timeout in seconds, store rollout and deletion timeout as kubectl duration |
| STORE_NAMESPACE, AIRFLOW_NAMESPACE, AIRFLOW_RELEASE | Kubernetes placement. Bundled store targets require STORE_NAMESPACE to be ukeire |

Bundled store is the single Postgres instance ukeire-store that `make store-up` deploys in ukeire namespace. It requires source and target at ukeire-store:5432, separate database names and source schema tpch_current.

## Setup

```bash
make ENV_FILE=local.env up
```

`make up` checks prerequisites, waits for Nebari operator, then runs two stages:

| Stage | Target | Result |
|---|---|---|
| Platform | `make ENV_FILE=local.env de-up` | Data Engineering Pack with Airflow and Marquez in AIRFLOW_NAMESPACE |
| Example | `make ENV_FILE=local.env example-up` | Python environment, application image loaded into kind, Postgres store in ukeire namespace, initialized databases, deployed DAG |

Stages rerun independently. `make example-up` redeploys the example on an existing platform.

![Deployment on kind-ukeire cluster](figure-8-deployment.svg)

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

Each task prints one JSON summary line in its Airflow log: delivery id, month, observation sequence, status and effects such as delivery_created, source_read or publication_changed. A held delivery also prints its evidence and writes a Kubernetes termination message.

## Reset and teardown

| Goal | Command |
|---|---|
| Restore source data | `make ENV_FILE=local.env source-reset` |
| Delete store, data and Secrets | `make ENV_FILE=local.env store-delete CONFIRM_STORE_DELETE=kind-ukeire:ukeire` |
| Recreate store after deletion | `make ENV_FILE=local.env store-up store-init dag-deploy` |
| Delete cluster | `make ENV_FILE=local.env cluster-delete CONFIRM_CLUSTER_DELETE=kind-ukeire` |

Store data and Secrets live independently of Data Engineering Pack release. Deleting the store does not touch Airflow or Marquez metadata.
