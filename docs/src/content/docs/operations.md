---
title: Operations
description: "Production checks, monitoring, backup, migration, upgrade, and rollback."
---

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
- Marquez uses managed PostgreSQL with `marquez.postgresql.enabled=false`,
  `marquez.marquez.db.host`, and `marquez.marquez.existingSecretName`.
- Airflow, Marquez API, and Marquez Web images are pinned by digest.
- `marquez.marquez.migrateOnStartup=false`.
- Any Marquez database migration is handled as a controlled release step around
  a managed PostgreSQL backup.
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
- Marquez database migrations are provided by the official Marquez chart. The
  local/demo profiles allow startup migrations by default; production mode
  requires `marquez.marquez.migrateOnStartup=false` so migrations happen during
  an explicit release window after a managed PostgreSQL backup.

CI smoke validator exercises install path against temporary k3d cluster.
It installs chart, checks Airflow and Marquez health, emits sample dataset
lineage, runs sample Airflow DAG, verifies completed DAG lineage in Marquez,
and checks Marquez Web:

```bash
scripts/validate-ci-smoke.sh
```

## Upgrade Procedure

1. Render the new chart and compare the diff.
2. Confirm production guardrails pass with `global.production=true`.
3. Back up Airflow metadata and Marquez PostgreSQL through the managed database
   services that own those stores.
4. If Marquez migrations are required, run them as a controlled database change
   using the Marquez image version being deployed.
5. Upgrade release. Before running `helm upgrade`, wait for Kubernetes to remove
   completed Airflow bootstrap Jobs.
6. Wait for Airflow, Marquez, and NebariApp readiness.
7. Run `scripts/validate-nebari-browser.cjs` or the equivalent staging gate.
8. Verify dashboards and logs.

### Bootstrap user and gateway login defaults

The chart no longer creates the upstream bootstrap Admin user
(`airflow.createUserJob.enabled=false`), and the gateway enforces login in front
of Airflow whenever `airflow.keycloakWebSSO.enabled` is `false`. If an install
used the plain chart defaults before this change:

- Turning off the user Job does not delete a user it already created. Delete
  that user, or reset its password, from the Airflow UI or with
  `airflow users delete` / `airflow users reset-password` in an Airflow pod.
- Users now pass the Nebari Keycloak login at the gateway before they reach
  Airflow's own login page. Scripts that call the Airflow API on the public
  hostname with Airflow credentials are stopped at the gateway. Turn on
  `airflow.keycloakWebSSO` (see `values-nebari.yaml`), or set
  `nebariapp.airflow.auth.enforceAtGateway` explicitly to keep the old behavior.
- To keep a bootstrap user, set `airflow.createUserJob.enabled=true` with your
  own `airflow.createUserJob.defaultUser` values.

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
