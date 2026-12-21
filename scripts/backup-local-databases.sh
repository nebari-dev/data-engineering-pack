#!/usr/bin/env bash
set -euo pipefail

usage() {
  cat <<'EOF'
Back up or restore the local/demo in-cluster PostgreSQL databases.

This helper is for local Nebari/NIC validation profiles that use chart-managed
PostgreSQL. Production installs should use the managed database platform's
snapshot and restore workflow instead.

Usage:
  scripts/backup-local-databases.sh backup
  CONFIRM_RESTORE=true RESTORE_DIR=/path/to/backup scripts/backup-local-databases.sh restore

Useful overrides:
  NAMESPACE=data-engineering
  RELEASE_NAME=data-eng
  BACKUP_DIR=/tmp/nebari-pack-backups/<timestamp>
EOF
}

mode="${1:-backup}"
namespace="${NAMESPACE:-data-engineering}"
release="${RELEASE_NAME:-data-eng}"
backup_dir="${BACKUP_DIR:-/tmp/nebari-pack-backups/$(date -u +%Y%m%dT%H%M%SZ)}"
restore_dir="${RESTORE_DIR:-}"

require_command() {
  command -v "$1" >/dev/null || {
    echo "Missing required command: $1" >&2
    exit 2
  }
}

run_postgres() {
  local pod="$1"
  shift
  kubectl -n "${namespace}" exec -i "${pod}" -c postgresql -- sh -ec '
    if [ -n "${POSTGRES_PASSWORD_FILE:-}" ]; then
      POSTGRES_PASSWORD="$(cat "$POSTGRES_PASSWORD_FILE")"
    fi
    export PGPASSWORD="${POSTGRES_PASSWORD:?Missing PostgreSQL password}"
    exec "$@" -w -h 127.0.0.1 -p "${POSTGRESQL_PORT_NUMBER:-5432}" \
      -U "${POSTGRES_USER:-postgres}" -d "${POSTGRES_DB:-${POSTGRES_DATABASE:-postgres}}"
  ' sh "$@"
}

require_command kubectl

case "${mode}" in
  -h|--help)
    usage
    ;;
  backup)
    umask 077
    mkdir -p "${backup_dir}"
    pending="$(mktemp -d "${backup_dir}/.pending.XXXXXXXX")"
    trap 'rm -f "${pending}/airflow-metadata.sql" "${pending}/marquez.sql"; rmdir "${pending}"' EXIT
    run_postgres "${release}-postgresql-0" pg_dump --clean --if-exists </dev/null > "${pending}/airflow-metadata.sql"
    run_postgres "${release}-marquez-postgresql-0" pg_dump --clean --if-exists </dev/null > "${pending}/marquez.sql"
    mv "${pending}/airflow-metadata.sql" "${pending}/marquez.sql" "${backup_dir}/"
    echo "Local database backups written to ${backup_dir}"
    ;;
  restore)
    if [[ "${CONFIRM_RESTORE:-false}" != "true" ]]; then
      echo "Refusing restore without CONFIRM_RESTORE=true" >&2
      exit 2
    fi
    if [[ -z "${restore_dir}" || ! -s "${restore_dir}/airflow-metadata.sql" || ! -s "${restore_dir}/marquez.sql" ]]; then
      echo "Set RESTORE_DIR to a backup directory containing airflow-metadata.sql and marquez.sql" >&2
      exit 2
    fi
    run_postgres "${release}-postgresql-0" psql -X -v ON_ERROR_STOP=1 < "${restore_dir}/airflow-metadata.sql"
    run_postgres "${release}-marquez-postgresql-0" psql -X -v ON_ERROR_STOP=1 < "${restore_dir}/marquez.sql"
    echo "Local database restore completed from ${restore_dir}"
    ;;
  *)
    usage >&2
    exit 2
    ;;
esac
