---
title: Operations
description: "Production checks, monitoring, backup, migration, upgrade, and rollback."
---

## Production Checklist

Check [production inputs](/deployment/#production), test database restores
and verify gateway and Launchpad access in staging.

## Browser validation

Install Playwright and Chromium from repository root with Node.js and npm.

```bash
npm ci --prefix ci/browser
ci/browser/node_modules/.bin/playwright install chromium
export NODE_PATH="$PWD/ci/browser/node_modules"
```

For existing installations, export `NEBARI_BASE_DOMAIN`, `KEYCLOAK_USERNAME`
and `KEYCLOAK_PASSWORD` for your test account with [Airflow access](/airflow/#roles-and-groups).

```bash
./scripts/validate-nebari-browser.cjs
```

Playwright checks Launchpad, access to Airflow DAGs and Marquez Web.
Set `SKIP_LANDING=true` to skip Launchpad. To check anonymous access to Marquez,
export `EXPECT_MARQUEZ_AUTH_URL` before running Playwright. For example, use
`https://keycloak.<base-domain>/realms/<realm>/protocol/openid-connect/auth`.
Playwright expects HTTP 401 or redirect to that endpoint.

Playwright ignores certificate errors. Verify TLS and permissions in your browser. With default
group mappings, confirm users outside all mapped groups cannot sign in.
Keep screenshots and reports in `ARTIFACT_DIR` private. To save session
cookies, set `STORAGE_STATE` to your private output file path.

## Local E2E Validation

:::caution[Disposable Nebari clusters only]
`scripts/validate-nebari-e2e.sh` uninstalls any matching release before
installation, even with `KEEP_INSTALLED=true`. Defaults target `data-eng`
in `data-engineering`.
:::

To test [hardened settings](/deployment/#hardened-baseline), use
[browser validation](#browser-validation) credentials and export
`MARQUEZ_POSTGRES_PASSWORD`. For private CA trust, also export
`VALUES_FILES="values-nebari.yaml values-nebari-ca.yaml"`.

```bash
HELM_EXTRA_ARGS='-f values-hardened.yaml' ./scripts/validate-nebari-e2e.sh
```

Wrapper runs browser and sample lineage checks after install and upgrade. Set `VALIDATE_DAG_LINEAGE=true` to run sample DAG.
`KEEP_INSTALLED=true` skips final uninstall. PVC deletion requires
`DELETE_PVCS=true` and Bash with `mapfile` support.

## Monitoring

- **Airflow** · Monitor API availability, scheduler heartbeat, task backlog,
  failures, retries, worker capacity and restarts. Check database, broker
  and result backend connectivity.
- **Marquez** · Monitor API health, Web availability, OpenLineage ingestion
  failures, PostgreSQL connections, storage, latency and backups.
- **NebariApp** · Check `Ready`, `RoutingReady`, `TLSReady` and `AuthReady`.

## Backup And Restore

Back up databases and Secrets before changing versions, schemas,
credentials or storage. Use managed backup and restore procedures in production.

- **Airflow** · Back up metadata, stored logs and referenced Secrets.
  Test decryption of saved connections and variables with restored Fernet key.
  Include durable Celery result data in restore plan.
- **Marquez** · Back up PostgreSQL. Record deployed chart and image versions.
  Restore in staging and verify Marquez Web can read runs, jobs and datasets.

### Demo backups

This script backs up both bundled PostgreSQL databases. Save signing keys
and Fernet key separately.

```bash
scripts/backup-local-databases.sh backup
```

Restore overwrites database contents. Set `RESTORE_DIR` to backup directory
printed by previous command.

```bash
CONFIRM_RESTORE=true RESTORE_DIR="${RESTORE_DIR:?}" scripts/backup-local-databases.sh restore
```

## Migration Validation

- Verify Airflow migration Job against restored metadata in staging.
- Demo Marquez runs migrations at API startup. Production disables startup
  migrations. Apply required migrations during planned release window.

[Standalone smoke](/local-development/#run-the-pack-without-nebari)
covers fresh installs and Marquez configuration changes. Validate upgrades
with retained data separately.

## Upgrade Procedure

1. Render with `global.production=true` and review changes.
2. [Back up both databases](#backup-and-restore). Run required Marquez
   migrations with incoming Marquez image.
3. Before running `helm upgrade`, wait for Kubernetes to remove completed
   Airflow bootstrap Jobs.
4. Upgrade and wait for Airflow, Marquez and NebariApp readiness.
5. Verify [browser access](#browser-validation), Airflow roles and lineage.

Upgrades preserve existing Airflow accounts. For default `admin`, run
`airflow users reset-password --username admin` or, once another administrator
can sign in, `airflow users delete --username admin`.

## Rollback Procedure

1. Pause deployment automation. Roll back Helm release or Argo CD revision.
2. Restore matching backups for databases with irreversible migrations.
3. Confirm readiness, browser access and OpenLineage delivery before
   resuming automation.

## Capacity Notes

Size the environment from observed usage:

- DAG count and parse duration drive Airflow scheduler and DAG processor needs.
- task concurrency and executor choice drive worker CPU/memory and broker load.
- OpenLineage event volume drives Marquez API, database write throughput, and
  retention settings.
- Marquez retention should be explicit for high-volume environments.
