# Operations

This page describes the production operating model for the pack. It is not a
replacement for your platform runbooks, but it lists the service-specific checks
and release steps this chart expects.

## Production Checklist

Before installing with `global.production=true`, confirm:

- `global.nebari.baseDomain` is the real Nebari base domain.
- Airflow uses the official pinned image or a digest-pinned derivative image
  with required providers installed.
- `airflow.pipPackages.installAtRuntime=false`.
- Airflow metadata database, result backend, broker, Fernet, API, and JWT
  secrets exist before sync.
- Airflow remote logging is configured for task logs.
- Marquez uses managed PostgreSQL through `marquez.externalDatabase`.
- Airflow, Marquez API, Marquez Web, and the PostgreSQL client image used by
  Marquez readiness/migration jobs are pinned by digest.
- `marquez.api.migrateOnStartup=false`.
- Any Marquez migration is run through `marquez.migrationJob`.
- NetworkPolicies include the real gateway namespace and any extra approved
  namespaces.
- ArgoCD or Helm has a tested rollback path.

## Local E2E Validation

Use the local wrapper when validating against a real Nebari/NIC cluster:

```bash
NEBARI_BASE_DOMAIN=<nebari-base-domain> \
./scripts/validate-nebari-e2e.sh
```

The wrapper installs from the current working tree, waits for readiness, emits
an OpenLineage smoke event, validates Airflow and Marquez in a browser with
Playwright, performs a harmless Helm upgrade, validates again, and uninstalls.

The wrapper does not delete PVCs unless `DELETE_PVCS=true`.
If a local test operator leaves NebariApp finalizers stuck during uninstall,
rerun with `FORCE_NEBARIAPP_FINALIZER_CLEANUP=true`.

Set `KEEP_INSTALLED=true` when you want to inspect the deployed Airflow and
Marquez URLs after validation. Set `VALIDATE_DAG_LINEAGE=true` to also copy the
sample DAG into Airflow, trigger it, and verify that DAG-emitted OpenLineage
appears in Marquez.

For hardened local validation, include NetworkPolicies:

```bash
NEBARI_BASE_DOMAIN=<nebari-base-domain> \
VALIDATE_DAG_LINEAGE=true \
HELM_EXTRA_ARGS='--set networkPolicy.enabled=true --set networkPolicy.allowSameNamespace=false --set networkPolicy.allowedNamespaces[0]=envoy-gateway-system --set networkPolicy.allowedNamespaces[1]=nebari-system' \
./scripts/validate-nebari-e2e.sh
```

Also include the namespace that runs Nebari Launchpad health checks, commonly
`nebari-system`, when `allowSameNamespace=false`. Otherwise the public routes
can work while Launchpad still marks the services unhealthy.

The Airflow-to-Marquez NetworkPolicy selector is configurable through
`networkPolicy.airflowPodSelector`, and the Airflow API Server selector through
`networkPolicy.airflowApiServerPodSelector`. Override these values if the
upstream Airflow chart changes pod labels in a future version.

## Monitoring

At minimum, production monitoring should cover:

- Airflow API/UI availability
- Airflow scheduler heartbeat
- queued, running, failed, and retrying task counts
- worker capacity and pod restarts
- Airflow metadata database connectivity
- Airflow broker/result backend connectivity
- Marquez API admin health endpoint
- Marquez Web availability
- Marquez PostgreSQL connection count, storage, latency, and backups
- OpenLineage event ingestion failures
- NebariApp `Ready`, `RoutingReady`, `TLSReady`, and `AuthReady` conditions

## Backup And Restore

The pack does not own production backups. In production mode it requires the
stateful stores to be external services, so the platform team that operates
those services owns backup scheduling, retention, restore testing, encryption,
and access control. The chart's responsibility is to make the state boundaries
clear and to avoid hiding production state inside disposable pods.

Back up before every controlled migration or chart upgrade that changes a
stateful service version, schema, secret, or persistence setting.

Airflow:

- Back up the external metadata database. This contains DAG run history, task
  instance state, schedules, variables, connections metadata, and other Airflow
  control-plane state.
- Confirm Fernet/API/JWT secrets are stored outside Helm and can be restored.
  The Fernet key is required to decrypt encrypted Airflow connection and
  variable values.
- Keep DAGs in version control.
- Store task logs remotely and verify read access after restore.
- Treat broker state as transient unless your executor/backend requires a
  different recovery procedure. If your result backend stores durable records,
  include it in your platform backup plan.

Marquez:

- Back up the managed PostgreSQL database. This contains namespaces, jobs,
  datasets, runs, and ingested OpenLineage event state.
- Record the Marquez image tag and chart version used for each migration.
- Test restoring Marquez into a staging namespace and verify the Web UI can read
  restored jobs, datasets, and runs.

The chart-managed PostgreSQL instances in demo/local profiles are not the
production backup model. They are useful for development and CI only.

For local/demo profiles that use chart-managed PostgreSQL, the helper below can
create SQL dumps for Airflow metadata and Marquez:

```bash
scripts/backup-local-databases.sh backup
```

Restore is intentionally guarded because it overwrites local database state:

```bash
CONFIRM_RESTORE=true RESTORE_DIR=/tmp/nebari-pack-backups/<timestamp> \
scripts/backup-local-databases.sh restore
```

Do not use that helper as a substitute for managed database snapshot and restore
procedures in production.

## Migration Validation

There are two migration paths to account for:

- Airflow metadata database migrations are handled by the upstream Airflow Helm
  chart. Before upgrading Airflow or the Airflow chart in production, back up
  the external Airflow metadata database and verify the Airflow migration job
  succeeds in staging.
- Marquez database migrations are controlled by this pack. Production mode
  requires `marquez.api.migrateOnStartup=false`; run migrations explicitly with
  `marquez.migrationJob.enabled=true` and a unique
  `marquez.migrationJob.runId`. The run id must be 20 characters or fewer and
  label-safe because Kubernetes copies Job names into labels.

The CI smoke validator exercises the Marquez migration path against the
temporary k3d install. It installs the chart, verifies Airflow and Marquez,
performs a Helm upgrade that disables startup migrations and runs the controlled
Marquez migration Job, waits for the Job to complete, and then emits another
OpenLineage event to verify Marquez still accepts writes:

```bash
scripts/validate-ci-smoke.sh
```

Set `VALIDATE_MARQUEZ_MIGRATION=false` only when debugging an unrelated smoke
test failure.

## Upgrade Procedure

1. Render the new chart and compare the diff.
2. Confirm production guardrails pass with `global.production=true`.
3. Back up Airflow metadata and Marquez PostgreSQL through the managed database
   services that own those stores.
4. If Marquez migrations are required, run `marquez.migrationJob.enabled=true`
   with a new `marquez.migrationJob.runId`.
5. Upgrade the release.
6. Wait for Airflow, Marquez, and NebariApp readiness.
7. Run the browser validation wrapper or the equivalent staging gate.
8. Verify dashboards and logs.

## Rollback Procedure

1. Stop additional deploy automation for the release.
2. Roll back the Helm release or ArgoCD revision.
3. If the failed upgrade ran irreversible database migrations, restore the
   matching database backup instead of relying only on workload rollback.
4. Wait for Airflow, Marquez, and NebariApp readiness.
5. Run browser validation and OpenLineage smoke validation.
6. Resume deploy automation only after the rollback is verified.

## Capacity Notes

Size the environment from observed usage:

- DAG count and parse duration drive Airflow scheduler and DAG processor needs.
- task concurrency and executor choice drive worker CPU/memory and broker load.
- OpenLineage event volume drives Marquez API, database write throughput, and
  retention settings.
- Marquez retention should be explicit for high-volume environments.
