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

secret_value() {
  local name key
  name="$1"
  key="$2"
  kubectl -n "${namespace}" get secret "${name}" -o "jsonpath={.data.${key}}" | base64 -d
}

backup_airflow() {
  local password
  password="$(secret_value "${release}-postgresql" postgres-password)"
  kubectl -n "${namespace}" exec "${release}-postgresql-0" -- \
    env PGPASSWORD="${password}" pg_dump --clean --if-exists -U postgres -d postgres \
    > "${backup_dir}/airflow-metadata.sql"
}

backup_marquez() {
  local password
  password="$(secret_value "${release}-nebari-data-engineering-pack-marquez-db" password)"
  kubectl -n "${namespace}" exec "${release}-nebari-data-engineering-pack-marquez-pg-0" -- \
    env PGPASSWORD="${password}" pg_dump --clean --if-exists -U marquez -d marquez \
    > "${backup_dir}/marquez.sql"
}

restore_airflow() {
  local password
  password="$(secret_value "${release}-postgresql" postgres-password)"
  kubectl -n "${namespace}" exec -i "${release}-postgresql-0" -- \
    env PGPASSWORD="${password}" psql -v ON_ERROR_STOP=1 -U postgres -d postgres \
    < "${restore_dir}/airflow-metadata.sql"
}

restore_marquez() {
  local password
  password="$(secret_value "${release}-nebari-data-engineering-pack-marquez-db" password)"
  kubectl -n "${namespace}" exec -i "${release}-nebari-data-engineering-pack-marquez-pg-0" -- \
    env PGPASSWORD="${password}" psql -v ON_ERROR_STOP=1 -U marquez -d marquez \
    < "${restore_dir}/marquez.sql"
}

require_command kubectl

case "${mode}" in
  -h|--help)
    usage
    ;;
  backup)
    mkdir -p "${backup_dir}"
    backup_airflow
    backup_marquez
    echo "Local database backups written to ${backup_dir}"
    ;;
  restore)
    if [[ "${CONFIRM_RESTORE:-false}" != "true" ]]; then
      echo "Refusing restore without CONFIRM_RESTORE=true" >&2
      exit 2
    fi
    if [[ -z "${restore_dir}" || ! -f "${restore_dir}/airflow-metadata.sql" || ! -f "${restore_dir}/marquez.sql" ]]; then
      echo "Set RESTORE_DIR to a backup directory containing airflow-metadata.sql and marquez.sql" >&2
      exit 2
    fi
    restore_airflow
    restore_marquez
    echo "Local database restore completed from ${restore_dir}"
    ;;
  *)
    usage >&2
    exit 2
    ;;
esac

