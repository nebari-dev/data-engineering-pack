#!/usr/bin/env bash
set -euo pipefail

mode="${1:?Expected Ukeire deployment or source operation}"
: "${KUBE_CONTEXT:?Set KUBE_CONTEXT explicitly}"
kubectl_cmd=(kubectl --context "$KUBE_CONTEXT")
store=("${kubectl_cmd[@]}" -n "$STORE_NAMESPACE")

# Read named variables from exported Make settings. Keep passwords out of process arguments.
ensure_config() {
    local target=("${kubectl_cmd[@]}" -n "$1")
    local kind="$2" name="$3" desired current
    local create=(create "$kind")
    shift 3
    if [ "$kind" = secret ]; then
        create+=(generic)
    fi
    create+=("$name" --from-env-file=/dev/stdin)
    current=$("${target[@]}" get "$kind" "$name" --ignore-not-found -o jsonpath='{.data}')
    if [ -z "$current" ]; then
        printf '%s\n' "$@" | "${target[@]}" "${create[@]}"
        return
    fi
    desired=$(printf '%s\n' "$@" | "${target[@]}" "${create[@]}" --dry-run=client -o jsonpath='{.data}')
    if [ "$desired" != "$current" ]; then
        printf 'Existing %s/%s differs from requested store settings\n' "$kind" "$name" >&2
        exit 1
    fi
}

check_bundled_store() {
    local expected_store=ukeire-store:5432
    if [[ ! "${TARGET_DB_OWNER_ROLE:-}" =~ ^[a-z_][a-z0-9_]{0,62}$ ]]; then
        printf 'TARGET_DB_OWNER_ROLE must be simple PostgreSQL identifier\n' >&2
        exit 1
    fi
    if [[ "$STORE_NAMESPACE" != ukeire && "$STORE_NAMESPACE" != ukeire-?* ]] ||
        [ "$STORE_NAMESPACE" = "$AIRFLOW_NAMESPACE" ]; then
        printf 'Use separate store namespace named ukeire or ukeire-<suffix>\n' >&2
        exit 1
    fi
    if [ "$SOURCE_DB_HOST:$SOURCE_DB_PORT" != "$expected_store" ] ||
        [ "$TARGET_DB_HOST:$TARGET_DB_PORT" != "$expected_store" ]; then
        printf 'Bundled Ukeire store requires source and target at %s\n' "$expected_store" >&2
        exit 1
    fi
    if [ "$SOURCE_DB_NAME" = "$TARGET_DB_NAME" ]; then
        printf 'Source and target database names must differ\n' >&2
        exit 1
    fi
    if [ "$SOURCE_DB_SCHEMA" != tpch_current ]; then
        printf 'Bundled source uses tpch_current. Changing source requires separate setup.\n' >&2
        exit 1
    fi
}

init_job_state() {
    local conditions
    if ! conditions=$("${store[@]}" get job ukeire-init \
        -o jsonpath='{range .status.conditions[*]}{.type}={.status}{" "}{end}'); then
        printf 'Cannot inspect initialization Job state.\n' >&2
        return 1
    fi
    case " $conditions " in
        *" Failed=True "* | *" FailureTarget=True "*) printf 'failed\n' ;;
        *" Complete=True "*) printf 'complete\n' ;;
        *) printf 'running\n' ;;
    esac
}

init_job_logs() {
    local container
    for container in source initialize; do
        printf 'Logs from %s:\n' "$container" >&2
        "${store[@]}" logs job/ukeire-init \
            -c "$container" --tail=80 >&2 || true
    done
}

require_runtime_passwords() {
    : "${SOURCE_DB_PASSWORD:?Set SOURCE_DB_PASSWORD}"
    : "${TARGET_PUBLISHER_PASSWORD:?Set TARGET_PUBLISHER_PASSWORD}"
    : "${TARGET_READER_PASSWORD:?Set TARGET_READER_PASSWORD}"
    : "${TARGET_VALIDATOR_PASSWORD:?Set TARGET_VALIDATOR_PASSWORD}"
}

check_bundled_store
case "$mode" in
    dagster-secret)
        require_runtime_passwords
        : "${DAGSTER_NAMESPACE:?Set DAGSTER_NAMESPACE explicitly}"
        : "${UKEIRE_INSTANCE_ID:?Set stable UUID for Dagster installation}"
        if [ "$DAGSTER_NAMESPACE" = "$STORE_NAMESPACE" ]; then
            printf 'Use separate Dagster and store namespaces\n' >&2
            exit 1
        fi
        export DATACONTRACT_POSTGRES_USERNAME="$TARGET_READER_USER"
        export DATACONTRACT_POSTGRES_PASSWORD="$TARGET_READER_PASSWORD"
        ensure_config "$DAGSTER_NAMESPACE" secret ukeire-runtime \
            UKEIRE_INSTANCE_ID PGCONNECT_TIMEOUT PGOPTIONS \
            "SOURCE_DB_HOST=$SOURCE_DB_HOST.$STORE_NAMESPACE.svc" SOURCE_DB_PORT SOURCE_DB_NAME \
            SOURCE_DB_SCHEMA SOURCE_DB_USER SOURCE_DB_PASSWORD \
            "TARGET_DB_HOST=$TARGET_DB_HOST.$STORE_NAMESPACE.svc" TARGET_DB_PORT TARGET_DB_NAME \
            TARGET_DB_SCHEMA TARGET_PUBLISHER_USER TARGET_PUBLISHER_PASSWORD \
            TARGET_VALIDATOR_USER TARGET_VALIDATOR_PASSWORD \
            DATACONTRACT_POSTGRES_USERNAME DATACONTRACT_POSTGRES_PASSWORD
        ;;
    store-up)
        require_runtime_passwords
        : "${STORE_ADMIN_PASSWORD:?Set STORE_ADMIN_PASSWORD}"
        if [ -z "${SOURCE_ADMIN_PASSWORD:-}" ]; then
            SOURCE_ADMIN_PASSWORD="$STORE_ADMIN_PASSWORD"
        fi
        if {
            [ "$SOURCE_ADMIN_USER" != "$STORE_ADMIN_USER" ] ||
            [ "$SOURCE_ADMIN_PASSWORD" != "$STORE_ADMIN_PASSWORD" ];
        }; then
            printf 'Shared PostgreSQL instance requires one administrator login\n' >&2
            exit 1
        fi
        role_names=(administrator source_reader publisher reader validator)
        role_users=(
            "$STORE_ADMIN_USER" "$SOURCE_DB_USER" "$TARGET_PUBLISHER_USER"
            "$TARGET_READER_USER" "$TARGET_VALIDATOR_USER"
        )
        role_passwords=(
            "$STORE_ADMIN_PASSWORD" "$SOURCE_DB_PASSWORD" "$TARGET_PUBLISHER_PASSWORD"
            "$TARGET_READER_PASSWORD" "$TARGET_VALIDATOR_PASSWORD"
        )
        for ((left = 0; left < ${#role_names[@]}; left++)); do
            if [ "$TARGET_DB_OWNER_ROLE" = "${role_users[left]}" ]; then
                printf 'owner and %s share username\n' "${role_names[left]}" >&2
                exit 1
            fi
            for ((right = left + 1; right < ${#role_names[@]}; right++)); do
                if [ "${role_users[left]}" = "${role_users[right]}" ]; then
                    printf '%s and %s share username\n' \
                        "${role_names[left]}" "${role_names[right]}" >&2
                    exit 1
                fi
                if [ "${role_passwords[left]}" = "${role_passwords[right]}" ]; then
                    printf '%s and %s share password\n' \
                        "${role_names[left]}" "${role_names[right]}" >&2
                    exit 1
                fi
            done
        done
        "${kubectl_cmd[@]}" create namespace "$STORE_NAMESPACE" --dry-run=client -o yaml |
            "${kubectl_cmd[@]}" apply -f -
        ensure_config "$STORE_NAMESPACE" secret ukeire-store-admin STORE_ADMIN_USER STORE_ADMIN_PASSWORD
        ensure_config "$STORE_NAMESPACE" secret ukeire-roles \
            SOURCE_DB_USER SOURCE_DB_PASSWORD TARGET_PUBLISHER_USER TARGET_PUBLISHER_PASSWORD \
            TARGET_READER_USER TARGET_READER_PASSWORD TARGET_VALIDATOR_USER TARGET_VALIDATOR_PASSWORD
        ensure_config "$STORE_NAMESPACE" configmap ukeire-settings \
            SOURCE_DB_HOST SOURCE_DB_PORT SOURCE_DB_NAME SOURCE_DB_SCHEMA \
            TARGET_DB_HOST TARGET_DB_PORT TARGET_DB_NAME TARGET_DB_SCHEMA TARGET_DB_OWNER_ROLE \
            PGCONNECT_TIMEOUT PGOPTIONS
        "${store[@]}" apply -f deploy/store-service.yaml
        "${store[@]}" set image --local -f deploy/store.yaml postgres="$POSTGRES_IMAGE" -o yaml |
            "${store[@]}" apply -f -
        "${store[@]}" rollout status statefulset/ukeire-store --timeout="$STORE_OPERATION_TIMEOUT"
        ;;
    store-init)
        if ! existing_job=$("${store[@]}" get job ukeire-init \
            -o name --ignore-not-found); then
            printf 'Cannot inspect initialization Job.\n' >&2
            exit 1
        fi
        if [ -z "$existing_job" ]; then
            init_image=${STORE_INIT_IMAGE:-}
            if [ -z "$init_image" ]; then
                init_image=$("${kubectl_cmd[@]}" -n "$AIRFLOW_NAMESPACE" get statefulsets,deployments \
                    -l "tier=airflow,component=worker,release=$AIRFLOW_RELEASE" \
                    -o 'jsonpath={range .items[*].spec.template.spec.containers[?(@.name=="worker")]}{.image}{"\n"}{end}' |
                    sort -u)
                if [[ -z "$init_image" || "$init_image" == *$'\n'* ]]; then
                    printf 'Expected one distinct Airflow worker image for release %s\n' "$AIRFLOW_RELEASE" >&2
                    exit 1
                fi
            fi
            source_revision=${UKEIRE_SOURCE_REVISION:-HEAD}
            if ! revision=$(git rev-parse --quiet --verify --end-of-options "${source_revision}^{commit}"); then
                printf 'UKEIRE_SOURCE_REVISION=%s is not a commit in the local DE Pack checkout.\n' \
                    "$source_revision" >&2
                exit 1
            fi
            example_path=$(git rev-parse --show-prefix)
            repo_root=$(git rev-parse --show-toplevel)
            bundle_dir=$(mktemp -d "${TMPDIR:-/tmp}/ukeire-init.XXXXXX")
            trap 'rm -f -- "$bundle_dir/bootstrap.tar.gz"; rmdir -- "$bundle_dir"' EXIT
            git -C "$repo_root" archive --format=tar.gz --output="$bundle_dir/bootstrap.tar.gz" \
                "$revision:${example_path%/}" pyproject.toml uv.lock src sql contracts scripts/sync-runtime.sh \
                deploy/sql/generate_tpch_source.sql deploy/sql/prepare_tpch_source.sql
            "${store[@]}" rollout status statefulset/ukeire-store --timeout="$STORE_OPERATION_TIMEOUT"
            "${store[@]}" create configmap ukeire-source \
                --from-file=bootstrap.tar.gz="$bundle_dir/bootstrap.tar.gz" \
                --dry-run=client -o yaml | "${store[@]}" apply --server-side -f -
            "${store[@]}" set image --local -f deploy/init-job.yaml -o yaml \
                source="$POSTGRES_IMAGE" initialize="$init_image" |
                "${store[@]}" create -f -
            printf 'Initializing Ukeire store from %s\n' "$revision"
        fi
        init_wait_deadline=$((SECONDS + 330))
        while :; do
            state=$(init_job_state)
            case "$state" in
                complete)
                    printf 'Store initialization complete.\n'
                    break
                    ;;
                failed)
                    printf 'Initialization failed. Reset disposable Ukeire store before retrying.\n' >&2
                    init_job_logs
                    exit 1
                    ;;
            esac
            if (( SECONDS >= init_wait_deadline )); then
                printf 'Initialization did not reach terminal state. Inspect job/ukeire-init.\n' >&2
                init_job_logs
                exit 1
            fi
            sleep 2
        done
        ;;
    store-delete)
        if [ "${CONFIRM_STORE_DELETE:-}" != "$KUBE_CONTEXT:$STORE_NAMESPACE" ]; then
            printf 'Set CONFIRM_STORE_DELETE=%s:%s to delete Ukeire store resources and PVC\n' \
                "$KUBE_CONTEXT" "$STORE_NAMESPACE" >&2
            exit 1
        fi
        "${store[@]}" delete job/ukeire-init \
            --ignore-not-found --cascade=foreground --wait=true --timeout="$STORE_OPERATION_TIMEOUT"
        "${store[@]}" delete statefulset/ukeire-store \
            --ignore-not-found --cascade=foreground --wait=true --timeout="$STORE_OPERATION_TIMEOUT"
        "${store[@]}" delete pvc/data-ukeire-store-0 \
            --ignore-not-found --wait=true --timeout="$STORE_OPERATION_TIMEOUT"
        # Include Secrets and launcher permissions from earlier installations.
        "${store[@]}" delete \
            service/ukeire-store \
            configmap/ukeire-settings configmap/ukeire-source \
            secret/ukeire-store-admin secret/ukeire-roles secret/ukeire-source-admin \
            secret/ukeire-runtime secret/ukeire-validator \
            rolebinding/ukeire-launcher role/ukeire-launcher \
            --ignore-not-found
        ;;
    store-port-forward)
        "${store[@]}" port-forward --address 127.0.0.1 service/ukeire-store "$STORE_LOCAL_PORT:5432"
        ;;
    source-apply-total-change | source-apply-line-change | source-reset)
        if [ "$(init_job_state)" != complete ]; then
            printf 'Initialize bundled store before changing source data.\n' >&2
            exit 1
        fi
        source_database=$("${store[@]}" get configmap ukeire-settings -o jsonpath='{.data.SOURCE_DB_NAME}')
        : "${source_database:?Missing initialized source database name}"
        case "$mode" in
            source-apply-total-change) source_sql=deploy/sql/apply_total_change.sql ;;
            source-apply-line-change) source_sql=deploy/sql/apply_line_change.sql ;;
            source-reset) source_sql=deploy/sql/reset_source.sql ;;
        esac
        # Variables inside sh -c expand in store container.
        # shellcheck disable=SC2016
        "${store[@]}" exec -i pod/ukeire-store-0 \
            -c postgres -- sh -c '
PGPASSWORD="$POSTGRES_PASSWORD" exec psql -X -v ON_ERROR_STOP=1 \
    -h 127.0.0.1 -U "$POSTGRES_USER" -d "$1"
' sh "$source_database" < "$source_sql"
        ;;
    *)
        printf 'Unknown mode: %s\n' "$mode" >&2
        exit 1
        ;;
esac
