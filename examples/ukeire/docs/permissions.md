# Permissions

Four login roles take part. The critical separation is between validator role, which records the verdict, and publisher role, which moves publication pointer. Neither can perform the other's step. The source reader and reader roles only supply data access.

## Tasks

| Task | Secret | Credentials present | Permitted action | Cannot do alone |
|---|---|---|---|---|
| prepare_delivery | ukeire-runtime | source reader, publisher | read source rows, stage rows, register and bind delivery | record decision |
| validate_delivery | ukeire-validator | reader, validator | run checks and diagnostics as reader, record decision as validator | stage rows or publish |
| publish_delivery | ukeire-runtime | source reader, publisher | move pointer through guarded function | record passing decision |

Prepare and publish share one Secret. The publish pod receives the source reader credential without using it. Splitting that Secret would give each task only the credentials it uses.

## Roles

| Role | Login | Rights |
|---|---|---|
| owner | no | owns every gate table and function, register_delivery, bind_request, record_decision and publish_delivery run with its privileges |
| publisher | yes | read gate tables, insert staged rows, execute register_delivery, bind_request, publish_delivery |
| validator | yes | read gate tables, execute record_decision |
| reader | yes | read gate tables, temporary tables for Data Contract CLI |
| source reader | yes | read tpch_current.orders and tpch_current.lineitem |

Grants live in [sql/setup/target_access.sql](../sql/setup/target_access.sql) and [sql/setup/source_access.sql](../sql/setup/source_access.sql).

## Names in code

Each role name is a setting in the environment file passed with ENV_FILE. The validator shows how one name travels:

1. TARGET_VALIDATOR_USER holds the name.
2. `make store-up` writes it into Secret ukeire-validator under key TARGET_DB_USER.
3. `make store-init` reads it back and creates the role through placeholder {target_validator} in sql/setup/target_roles.sql and sql/setup/target_access.sql.
4. validate_delivery receives that Secret and connects as TARGET_DB_USER.

TARGET_DB_USER always means the login of the pod that reads it: publisher in ukeire-runtime, validator in ukeire-validator.

| Role | Settings | SQL placeholder | Task pod variable |
|---|---|---|---|
| owner | TARGET_DB_OWNER_ROLE | {target_owner} | none |
| publisher | TARGET_PUBLISHER_USER, TARGET_PUBLISHER_PASSWORD | {target_publisher} | TARGET_DB_USER in ukeire-runtime |
| validator | TARGET_VALIDATOR_USER, TARGET_VALIDATOR_PASSWORD | {target_validator} | TARGET_DB_USER in ukeire-validator |
| reader | TARGET_READER_USER, TARGET_READER_PASSWORD | {target_reader} | DATACONTRACT_POSTGRES_USERNAME in ukeire-validator |
| source reader | SOURCE_DB_USER, SOURCE_DB_PASSWORD | {source_user} | SOURCE_DB_USER in ukeire-runtime |

`make store-up` rejects any two logins, store administrator included, that share a username or password, and an owner name equal to any login.

## Boundaries

- PUBLIC cannot connect to the source or target database.
- A trigger rejects changes to staged rows of a registered delivery. A deferred foreign key rejects staged rows whose delivery is not registered by commit.
- record_decision() accepts only pending, validated or held, only from pending and only with a report. publish_delivery() accepts only a validated delivery with a passed report.
- The database trusts validator credential to submit a truthful report. record_decision() stores the report without rerunning Data Contract CLI.
- Target store administrator (STORE_ADMIN_USER) can override the target gate. Source administrator (SOURCE_ADMIN_USER) controls source access. In bundled store both databases share one Postgres instance, and `make store-up` requires one administrator login for both.
- Reader role runs validation SQL and can inspect gate data. Consumers need their own role.

## Database guards

Beyond grants and functions listed above, these guards apply. Store administrator can bypass all of them.

| Guard | Defined in | Enforces |
|---|---|---|
| absent UPDATE, DELETE, TRUNCATE grants | sql/setup/target_access.sql | runtime logins have no direct UPDATE, DELETE or TRUNCATE privileges on gate tables, TRUNCATE is blocked by privileges only, row triggers do not fire on it |
| staged keys and value checks | sql/setup/staging.sql | one row per delivery and order or line, line items need their order in same delivery, prices non negative, discount and tax between 0 and 1 |
| observation_sequence | sql/setup/publication.sql | identity assigned by database at registration, callers cannot supply it |
| delivery_request and publication keys | sql/setup/publication.sql | one binding per request, one pointer per month |
| pinned search path | sql/setup/delivery_functions.sql, sql/setup/decision_function.sql | owner functions run with `search_path = pg_catalog, pg_temp`, caller objects cannot be substituted |
| session time limits | ukeire-settings ConfigMap | PGOPTIONS sets statement_timeout and lock_timeout from DB_STATEMENT_TIMEOUT_MS and DB_LOCK_TIMEOUT_MS |

## Consumer access

The example has no consumer role. A deployment would add a login role with these grants, where placeholders match the settings TARGET_DB_NAME and TARGET_DB_SCHEMA:

```sql
GRANT CONNECT ON DATABASE <TARGET_DB_NAME> TO <consumer_role>;
GRANT USAGE ON SCHEMA <TARGET_DB_SCHEMA> TO <consumer_role>;
GRANT SELECT ON <TARGET_DB_SCHEMA>.accepted_order, <TARGET_DB_SCHEMA>.accepted_lineitem TO <consumer_role>;
```
