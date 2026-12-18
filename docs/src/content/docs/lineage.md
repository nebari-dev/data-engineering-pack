---
title: OpenLineage and Marquez
description: "Lineage transport settings, Marquez routing, database, and retention."
---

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

## Disable bundled Marquez

Disable both Marquez routes and Airflow lineage when running without a lineage backend:

```yaml
marquez:
  enabled: false
nebariapp:
  marquez:
    enabled: false
  marquezApi:
    enabled: false
airflow:
  config:
    openlineage:
      disabled: "True"
```

To send events to an external backend, keep Marquez and both routes disabled.
Replace the `airflow` block above with the backend's base URL and ingestion path:

```yaml
airflow:
  config:
    openlineage:
      disabled: "False"
  openlineage:
    transport:
      url: https://lineage.example.com
      endpoint: api/v1/lineage
```

## Marquez

The default profile deploys Marquez API, Marquez Web, and an in-cluster
PostgreSQL database. Production installs should use managed PostgreSQL:

```yaml
marquez:
  postgresql:
    enabled: false
  marquez:
    existingSecretName: marquez-external-db
    db:
      host: postgres.example.com
      port: 5432
      name: marquez
      user: marquez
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

The official Marquez chart can run migrations at API startup through
`marquez.marquez.migrateOnStartup=true`. Production profiles set it to `false`
so database migration timing is controlled by the release process around a
managed PostgreSQL backup and staged rollout.

```yaml
marquez:
  marquez:
    migrateOnStartup: false
```

Retention can be enabled with `marquez.marquez.dbRetention.enabled=true` and
tuned with:

- `marquez.marquez.dbRetention.frequencyMins`
- `marquez.marquez.dbRetention.numberOfRowsPerBatch`
- `marquez.marquez.dbRetention.retentionDays`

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
