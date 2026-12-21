---
title: OpenLineage and Marquez
description: "Lineage transport settings, Marquez routing, database, and retention."
---

## OpenLineage Settings

Airflow sends events to bundled Marquez API by default. Set
`airflow.openlineage.namespace` to group events. Keep base URL in
`airflow.openlineage.transport.url` and ingestion path in
`airflow.openlineage.transport.endpoint`. Helm rejects URLs containing
configured endpoint.

## Disable bundled Marquez

To run without lineage, disable Marquez, both routes and Airflow emission.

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

For external lineage, keep Marquez and both routes disabled. Replace only
`airflow` block above with your backend settings.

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

For bundled PostgreSQL, supply `marquez.postgresql.auth.password` or set
`marquez.postgresql.auth.existingSecret` to your Secret containing `password`
and `postgres-password`.

Production requires managed PostgreSQL. Supply password under
`marquez-db-password` in Secret named by `marquez.marquez.existingSecretName`.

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

Marquez Web proxies `/api` calls to Marquez API inside Kubernetes.
External clients use [separate API route](/architecture/#request-paths).

Bundled demo runs migrations at API startup. Production requires
`marquez.marquez.migrateOnStartup=false` and [controlled migrations](/operations/#migration-validation).

Marquez cleanup is disabled by default. To delete eligible lineage records,
set `marquez.marquez.dbRetention.enabled=true` in deployment values.
Under `marquez.marquez.dbRetention`, set `retentionDays` for record age,
`frequencyMins` for cleanup interval and `numberOfRowsPerBatch` for batch size.

## Smoke Test

For [Quickstart](/quickstart/) installations, submit one event from Airflow
API pod directly to Marquez and read back job details.

```bash
./scripts/emit-openlineage-smoke.sh
```

On disposable Quickstart clusters with GitSync disabled, verify DAG
execution and OpenLineage delivery together.

```bash
./scripts/validate-airflow-dag-lineage.sh
```

This copies sample DAG into running pods, triggers `openlineage_smoke` and
checks Marquez for completed lineage from that run. With GitSync enabled,
deliver `examples/airflow-dags/openlineage_smoke.py` through your DAG
repository instead.
