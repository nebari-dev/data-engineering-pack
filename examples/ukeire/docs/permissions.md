# Permissions

Four login roles run the gate. The core security boundary separates **`validator`** (records decisions) from **`publisher`** (moves the publication pointer)—neither can perform the other's step. `source reader` and `reader` are read-only.

## Tasks and roles

| Task | Connections | Permitted | Cannot do alone |
|---|---|---|---|
| `prepare_delivery` | `ukeire_source`, `ukeire_publisher` | Read source, stage rows, register and bind delivery | Record decision |
| `validate_delivery` | `ukeire_reader`, `ukeire_validator` | Run checks/diagnostics (`reader`); record decision (`validator`) | Stage or publish |
| `publish_delivery` | `ukeire_publisher` | Move pointer via guarded function | Record passing decision |

A fifth non-login **`owner`** role owns all gate tables and functions, which execute with owner privileges so runtime roles cannot modify staged rows, edit deliveries, or bypass state transitions directly (see `sql/setup/` for exact grants and triggers).

## Trust boundaries

- **Trusted DAG authors:** Other DAGs in the same Airflow instance can retrieve Airflow Connections.
- **Trusted validator:** The database records the `validator` role's report without rerunning Data Contract CLI.
- **Database admin:** The PostgreSQL superuser / store admin can bypass the gate and all schema guards.
- **Separate consumer role:** The `reader` role can inspect internal gate tables. Grant downstream consumers a dedicated read-only role on the accepted views only:

```sql
GRANT CONNECT ON DATABASE <TARGET_DB_NAME> TO <consumer_role>;
GRANT USAGE ON SCHEMA <TARGET_DB_SCHEMA> TO <consumer_role>;
GRANT SELECT ON <TARGET_DB_SCHEMA>.accepted_order, <TARGET_DB_SCHEMA>.accepted_lineitem TO <consumer_role>;
```

## Names in code

`make store-up` requires distinct usernames and passwords for the store administrator and four login roles. `TARGET_DB_OWNER_ROLE` requires a distinct name and has no login or password.
