# OpenLineage And Marquez

OpenLineage is the lineage contract for this pack. Airflow is the current
emitter, and Marquez is the current bundled lineage backend. Both can evolve
independently as additional emitters or backends are added.

## OpenLineage Settings

Airflow is configured with:

- `airflow.openlineage.namespace`
- `airflow.openlineage.transport.url`
- `airflow.openlineage.transport.endpoint`

By default, the transport URL points to the in-cluster Marquez API Service and
the endpoint is `api/v1/lineage`. The chart fails rendering if the endpoint is
accidentally included in both values.

If Marquez is disabled but Airflow remains enabled, point Airflow at an external
OpenLineage backend or disable OpenLineage in Airflow config:

```yaml
airflow:
  config:
    openlineage:
      disabled: "True"
```

## Marquez

Marquez can be disabled with:

```yaml
marquez:
  enabled: false
nebariapp:
  marquez:
    enabled: false
```

The default profile deploys Marquez API, Marquez Web, and an in-cluster
PostgreSQL database. Production installs should use managed PostgreSQL:

```yaml
marquez:
  postgresql:
    enabled: false
  externalDatabase:
    enabled: true
    host: postgres.example.com
    port: 5432
    database: marquez
    username: marquez
    sslMode: require
    existingSecretName: marquez-external-db
    passwordSecretKey: password
```

On Nebari installs, Marquez Web and Marquez API are exposed through separate
NebariApps:

- `lineage.<baseDomain>` routes to Marquez Web.
- `api.lineage.<baseDomain>` routes to Marquez API.

The separate API hostname is intentional. The NebariApp CRD routes every path in
one app to one backend Service, so external API clients need their own route.
Marquez Web still proxies browser `/api` calls to the in-cluster Marquez API
Service by default, and Airflow sends OpenLineage events to that in-cluster
Service as well.

When using the in-cluster database, explicitly set:

- `marquez.postgresql.auth.password`

Marquez migrations run at API startup by default through
`marquez.api.migrateOnStartup=true`. For production change windows, set it to
`false`, take a managed PostgreSQL backup through your platform's database
backup system, and run migrations as a controlled release step before rolling
the API deployment.

The chart includes a disabled-by-default migration Job for that controlled
release step:

```yaml
marquez:
  api:
    migrateOnStartup: false
  migrationJob:
    enabled: true
    runId: "2026-04-29"
```

`runId` is part of the Job name. Use a new value for each migration run so Helm
or ArgoCD creates a new immutable Job instead of trying to patch a completed
one. Keep it 20 characters or fewer and label-safe: start and end with an
alphanumeric character and use only alphanumeric characters, `-`, `_`, or `.`.

The migration Job runs the Marquez image's `db-migrate` command against the same
database configuration used by the API. The CI smoke test validates that this
controlled Job can run successfully and that Marquez still accepts OpenLineage
events after the migration step.

Retention can be enabled with `marquez.dbRetention.enabled=true` and tuned with:

- `marquez.dbRetention.frequencyMins`
- `marquez.dbRetention.numberOfRowsPerBatch`
- `marquez.dbRetention.retentionDays`

## Smoke Test

After install, emit a deterministic OpenLineage event:

```bash
./scripts/emit-openlineage-smoke.sh
```

Then validate that the browser UI includes the emitted job:

```bash
EXPECT_MARQUEZ_TEXT=nebari_pack_smoke \
KEYCLOAK_USERNAME=<test-user> \
KEYCLOAK_PASSWORD=<test-password> \
NEBARI_BASE_DOMAIN=<nebari-base-domain> \
./scripts/validate-nebari-browser.cjs
```

For a DAG-based test, copy
`examples/airflow-dags/openlineage_smoke.py` into your configured DAG repository
and trigger `openlineage_smoke` in Airflow.
