#!/usr/bin/env bash
set -euo pipefail

mode="${1:?Expected prepare-source or integration}"
case "$mode" in
    prepare-source) ;;
    integration)
        test -x .venv/bin/pytest || { printf 'Run make setup first\n' >&2; exit 1; }
        ;;
    *) printf 'Unknown mode: %s\n' "$mode" >&2; exit 1 ;;
esac

dump_file=data/tpch-slice.dump
prepare_sql=deploy/sql/prepare_tpch_source.sql
functions_sql=sql/tpch_functions.sql
for input in "$dump_file" "$prepare_sql" "$functions_sql"; do
    test -f "$input" && test -r "$input" || {
        printf 'Cannot read input: %s\n' "$input" >&2
        exit 1
    }
done

: "${SOURCE_DB_PASSWORD:=local-source-only}"
: "${STORE_ADMIN_PASSWORD:=local-admin-only}"
: "${SOURCE_ADMIN_PASSWORD:=$STORE_ADMIN_PASSWORD}"
: "${TARGET_PUBLISHER_PASSWORD:=local-target-only}"
: "${TARGET_READER_PASSWORD:=local-reader-only}"
: "${TARGET_VALIDATOR_PASSWORD:=local-validator-only}"
export SOURCE_DB_PASSWORD STORE_ADMIN_PASSWORD SOURCE_ADMIN_PASSWORD
export TARGET_PUBLISHER_PASSWORD TARGET_READER_PASSWORD TARGET_VALIDATOR_PASSWORD
case "${INTEGRATION_INSTANCES:-1}" in
    1) separate=false ;;
    2) separate=true ;;
    *) printf 'INTEGRATION_INSTANCES must be 1 or 2\n' >&2; exit 1 ;;
esac
if [ "$separate" = false ] && [ "$SOURCE_DB_NAME" = "$TARGET_DB_NAME" ]; then
    printf 'Source and target database names must differ\n' >&2
    exit 1
fi
if [ "$separate" = false ] && {
    [ "$SOURCE_ADMIN_USER" != "$STORE_ADMIN_USER" ] ||
    [ "$SOURCE_ADMIN_PASSWORD" != "$STORE_ADMIN_PASSWORD" ];
}; then
    printf 'Shared PostgreSQL instance requires one administrator login\n' >&2
    exit 1
fi
if [ "$separate" = true ] && [ "$POSTGRES_BIND_PORT" != 0 ]; then
    printf 'Two instance integration requires POSTGRES_BIND_PORT=0\n' >&2
    exit 1
fi

target_container="ukeire-target-$$"
source_container="$target_container"
if [ "$separate" = true ]; then
    source_container="ukeire-source-$$"
fi
cleanup() {
    docker stop "$target_container" >/dev/null 2>&1 || true
    if [ "$source_container" != "$target_container" ]; then
        docker stop "$source_container" >/dev/null 2>&1 || true
    fi
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
port_args=()
if [ "$mode" = integration ]; then
    port_args=(-p "${POSTGRES_BIND_HOST}:${POSTGRES_BIND_PORT}:5432")
fi
start_container() {
    local name="$1" admin_user="$2" admin_password="$3" ready=0
    docker run --rm -d --name "$name" "${port_args[@]}" \
        -e "POSTGRES_USER=$admin_user" \
        -e "POSTGRES_DB=postgres" \
        -e "POSTGRES_PASSWORD=$admin_password" "$POSTGRES_IMAGE" >/dev/null
    for _ in {1..30}; do
        if docker exec "$name" pg_isready -h 127.0.0.1 \
            -U "$admin_user" -d postgres >/dev/null 2>&1; then
            ready=1
            break
        fi
        sleep 1
    done
    if [ "$ready" -ne 1 ]; then
        printf 'PostgreSQL did not become ready: %s\n' "$name" >&2
        docker logs "$name" >&2
        exit 1
    fi
}

start_container "$target_container" "$STORE_ADMIN_USER" "$STORE_ADMIN_PASSWORD"
if [ "$separate" = true ]; then
    start_container "$source_container" "$SOURCE_ADMIN_USER" "$SOURCE_ADMIN_PASSWORD"
fi
docker exec "$target_container" createdb -U "$STORE_ADMIN_USER" "$TARGET_DB_NAME"
docker exec "$source_container" createdb -U "$SOURCE_ADMIN_USER" "$SOURCE_DB_NAME"
docker exec -i "$source_container" pg_restore --exit-on-error --no-owner --no-acl \
    -U "$SOURCE_ADMIN_USER" -d "$SOURCE_DB_NAME" < "$dump_file"
docker exec -i "$source_container" psql -X --single-transaction -v ON_ERROR_STOP=1 \
    -U "$SOURCE_ADMIN_USER" -d "$SOURCE_DB_NAME" -f - < "$functions_sql"
docker exec -i "$source_container" psql -X --single-transaction -v ON_ERROR_STOP=1 \
    -U "$SOURCE_ADMIN_USER" -d "$SOURCE_DB_NAME" -f - < "$prepare_sql"

if [ "$mode" = integration ]; then
    export TARGET_DB_USER="$TARGET_PUBLISHER_USER"
    export TARGET_DB_PASSWORD="$TARGET_PUBLISHER_PASSWORD"
    source_address="$(docker port "$source_container" 5432/tcp)"
    target_address="$(docker port "$target_container" 5432/tcp)"
    export SOURCE_DB_HOST="$POSTGRES_BIND_HOST" SOURCE_DB_PORT="${source_address##*:}"
    export TARGET_DB_HOST="$POSTGRES_BIND_HOST" TARGET_DB_PORT="${target_address##*:}"
    export PGOPTIONS="-c statement_timeout=${DB_STATEMENT_TIMEOUT_MS} -c lock_timeout=${DB_LOCK_TIMEOUT_MS}"
    export DATACONTRACT_POSTGRES_USERNAME="$TARGET_READER_USER"
    export DATACONTRACT_POSTGRES_PASSWORD="$TARGET_READER_PASSWORD"
    .venv/bin/python -m contract_delivery init
    .venv/bin/pytest -q -m integration
fi
