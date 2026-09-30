#!/usr/bin/env bash
set -euo pipefail

mode="${1:?Expected Ukeire deployment or source operation}"
: "${KUBE_CONTEXT:?Set KUBE_CONTEXT explicitly}"
kubectl_cmd=(kubectl --context "$KUBE_CONTEXT")
dag_configmap_name=ukeire-orders
dag_mount_path=/opt/airflow/dags/ukeire_orders

airflow_exec() {
    local resource="$1" container="$2"
    shift 2
    "${kubectl_cmd[@]}" -n "$AIRFLOW_NAMESPACE" exec -i \
        "$resource" -c "$container" -- \
        env AIRFLOW__LOGGING__LOGGING_LEVEL=WARNING "$@"
}

airflow_identity() {
    local resource="deployment/$AIRFLOW_RELEASE-dag-processor" container=dag-processor
    if [ "$1" = verify ]; then
        resource="statefulset/$AIRFLOW_RELEASE-worker"
        container=worker
    fi
    airflow_exec "$resource" "$container" python - "$@" \
        < scripts/airflow_identity.py
}

verify_worker() {
    airflow_exec "statefulset/$AIRFLOW_RELEASE-worker" worker python - \
        "$dag_mount_path" "$dag_checksum" "$APP_IMAGE" \
        "$STORE_NAMESPACE" worker "$DAG_DEPLOY_TIMEOUT" \
        < scripts/check_airflow_dag.py
    airflow_identity verify "$1"
}

dag_mount_ready() {
    "${kubectl_cmd[@]}" -n "$AIRFLOW_NAMESPACE" get "$1" -o json |
        python3 -c '
import json
import sys

resource = json.load(sys.stdin)
replicas = resource["spec"].get("replicas", 1)
if replicas != 1:
    sys.exit(f"Ukeire DAG verification supports one {sys.argv[1]} replica, found {replicas}")
pod = resource["spec"]["template"]["spec"]
names = {
    volume["name"]
    for volume in pod.get("volumes", [])
    if volume.get("configMap", {}).get("name") == sys.argv[3]
}
container = next(
    (item for item in pod.get("containers", []) if item["name"] == sys.argv[1]), None
)
if container is None:
    sys.exit(f"Missing Airflow container: {sys.argv[1]}")
mounts = [
    mount
    for mount in container.get("volumeMounts", [])
    if mount.get("name") in names and mount.get("mountPath") == sys.argv[2]
]
if not mounts:
    sys.exit(f"Missing {sys.argv[3]} mount in {sys.argv[1]} at {sys.argv[2]}")
if any(mount.get("subPath") or mount.get("subPathExpr") for mount in mounts):
    sys.exit(f"{sys.argv[3]} mount in {sys.argv[1]} cannot use subPath or subPathExpr")
' "$2" "$dag_mount_path" "$dag_configmap_name"
}

check_dag_root() {
    local resource="$1" container="$2" root
    if ! root=$(airflow_exec "$resource" "$container" \
        airflow config get-value core dags_folder); then
        printf 'Cannot read Dag discovery path from %s.\n' "$resource" >&2
        return 1
    fi
    root=${root%/}
    case "$dag_mount_path" in
        "$root" | "$root"/*) ;;
        *)
            printf '%s discovers Dags under %s, outside Ukeire mount %s.\n' \
                "$resource" "$root" "$dag_mount_path" >&2
            return 1
            ;;
    esac
}

check_airflow_mounts() {
    if ! dag_mount_ready "deployment/$AIRFLOW_RELEASE-dag-processor" dag-processor ||
        ! dag_mount_ready "statefulset/$AIRFLOW_RELEASE-worker" worker; then
        printf 'Airflow does not mount %s. Apply deploy/airflow-values.yaml during DE Pack deployment.\n' \
            "$dag_configmap_name" >&2
        exit 1
    fi
}

check_airflow_discovery() {
    check_dag_root "deployment/$AIRFLOW_RELEASE-dag-processor" dag-processor
    check_dag_root "statefulset/$AIRFLOW_RELEASE-worker" worker
}

check_target_schema() {
    local result
    if [[ ! "$TARGET_DB_SCHEMA" =~ ^[a-z_][a-z0-9_]{0,62}$ ]]; then
        printf 'TARGET_DB_SCHEMA must be simple PostgreSQL identifier.\n' >&2
        return 1
    fi
    # Variables inside sh -c expand in store container.
    # shellcheck disable=SC2016
    if ! result=$("${kubectl_cmd[@]}" -n "$STORE_NAMESPACE" exec -i pod/ukeire-store-0 \
        -c postgres -- sh -c '
PGPASSWORD="$POSTGRES_PASSWORD" PGOPTIONS="-c search_path=$1" \
    exec psql -X -h 127.0.0.1 -U "$POSTGRES_USER" -d "$2" -Atq -v ON_ERROR_STOP=1
' sh "$TARGET_DB_SCHEMA" "$TARGET_DB_NAME" < deploy/sql/check_target_schema.sql); then
        printf 'Cannot inspect target database %s. Check store availability and initialization.\n' \
            "$TARGET_DB_NAME" >&2
        return 1
    fi
    if [ "$result" != "$TARGET_DB_SCHEMA|t|$TARGET_DB_OWNER_ROLE" ]; then
        if [ "$result" = '|f|' ]; then
            printf 'Target schema %s is missing. Run make store-init for fresh store.\n' \
                "$TARGET_DB_SCHEMA" >&2
            printf 'Previously initialized store requires explicit disposable reset.\n' >&2
        else
            printf 'Target schema %s is incompatible. Explicitly reset disposable store before store-init.\n' \
                "$TARGET_DB_SCHEMA" >&2
        fi
        return 1
    fi
}

secret_data() {
    python3 -c '
import json
import sys

data = json.load(sys.stdin)["data"]
print(json.dumps(data, sort_keys=True))
'
}

ensure_secret() {
    local name="$1"
    local desired current
    shift
    if "${kubectl_cmd[@]}" -n "$STORE_NAMESPACE" get secret "$name" >/dev/null 2>&1; then
        desired=$("${kubectl_cmd[@]}" -n "$STORE_NAMESPACE" create secret generic "$name" \
            "$@" --dry-run=client -o json | secret_data)
        current=$("${kubectl_cmd[@]}" -n "$STORE_NAMESPACE" get secret "$name" \
            -o json | secret_data)
        if [ "$desired" != "$current" ]; then
            printf 'Existing Secret %s differs from requested connection settings\n' "$name" >&2
            exit 1
        fi
    else
        "${kubectl_cmd[@]}" -n "$STORE_NAMESPACE" create secret generic "$name" "$@"
    fi
}

render_images() {
    local manifest="$1" rendered
    shift
    if ! rendered=$("${kubectl_cmd[@]}" set image -f "$manifest" "$@" --local -o yaml); then
        return 1
    fi
    if [ -n "$rendered" ]; then
        printf '%s\n' "$rendered"
    else
        cat "$manifest"
    fi
}

check_bundled_store() {
    local expected_store=ukeire-store:5432
    if [[ ! "${TARGET_DB_OWNER_ROLE:-}" =~ ^[a-z_][a-z0-9_]{0,62}$ ]]; then
        printf 'TARGET_DB_OWNER_ROLE must be simple PostgreSQL identifier\n' >&2
        exit 1
    fi
    if [ "$STORE_NAMESPACE" != ukeire ] || [ "$STORE_NAMESPACE" = "$AIRFLOW_NAMESPACE" ]; then
        printf 'Bundled Ukeire store requires separate ukeire namespace\n' >&2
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
    if ! conditions=$("${kubectl_cmd[@]}" -n "$STORE_NAMESPACE" get job ukeire-init \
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
        "${kubectl_cmd[@]}" -n "$STORE_NAMESPACE" logs job/ukeire-init \
            -c "$container" --tail=80 >&2 || true
    done
}

case "$mode" in
    dag-bootstrap)
        existing_configmap=$("${kubectl_cmd[@]}" -n "$AIRFLOW_NAMESPACE" get configmap "$dag_configmap_name" \
            -o name --ignore-not-found)
        if [ -z "$existing_configmap" ]; then
            "${kubectl_cmd[@]}" -n "$AIRFLOW_NAMESPACE" create configmap "$dag_configmap_name" \
                --from-file=.airflowignore=dags/.airflowignore
        elif [ "$("${kubectl_cmd[@]}" -n "$AIRFLOW_NAMESPACE" get configmap "$dag_configmap_name" \
            -o jsonpath='{.data.\.airflowignore}')" != "$(< dags/.airflowignore)" ]; then
            printf 'Existing %s ConfigMap lacks required Airflow ignore rule.\n' \
                "$dag_configmap_name" >&2
            exit 1
        fi
        ;;
    store-up)
        check_bundled_store
        : "${STORE_ADMIN_PASSWORD:?Set STORE_ADMIN_PASSWORD}"
        : "${SOURCE_DB_PASSWORD:?Set SOURCE_DB_PASSWORD}"
        : "${TARGET_PUBLISHER_PASSWORD:?Set TARGET_PUBLISHER_PASSWORD}"
        : "${TARGET_READER_PASSWORD:?Set TARGET_READER_PASSWORD}"
        : "${TARGET_VALIDATOR_PASSWORD:?Set TARGET_VALIDATOR_PASSWORD}"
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
        if ! worker_service_account=$("${kubectl_cmd[@]}" -n "$AIRFLOW_NAMESPACE" \
            get statefulset "$AIRFLOW_RELEASE-worker" \
            -o jsonpath='{.spec.template.spec.serviceAccountName}'); then
            printf 'Airflow worker must be deployed before store-up.\n' >&2
            exit 1
        fi
        if [ -z "$worker_service_account" ] || [ "$worker_service_account" = default ]; then
            printf 'Airflow worker needs dedicated service account for Ukeire pod access.\n' >&2
            exit 1
        fi
        "${kubectl_cmd[@]}" create namespace "$STORE_NAMESPACE" --dry-run=client -o yaml |
            "${kubectl_cmd[@]}" apply -f -
        admin_secret_args=(
            --from-literal=POSTGRES_USER="$STORE_ADMIN_USER"
            --from-literal=POSTGRES_DB=postgres
            --from-literal=POSTGRES_PASSWORD="$STORE_ADMIN_PASSWORD"
            --from-literal=PGHOST="$TARGET_DB_HOST"
            --from-literal=PGPORT="$TARGET_DB_PORT"
            --from-literal=PGUSER="$STORE_ADMIN_USER"
            --from-literal=PGDATABASE=postgres
            --from-literal=PGPASSWORD="$STORE_ADMIN_PASSWORD"
            --from-literal=STORE_ADMIN_USER="$STORE_ADMIN_USER"
            --from-literal=STORE_ADMIN_PASSWORD="$STORE_ADMIN_PASSWORD"
        )
        source_admin_secret_args=(
            --from-literal=SOURCE_ADMIN_USER="$SOURCE_ADMIN_USER"
            --from-literal=SOURCE_ADMIN_PASSWORD="$SOURCE_ADMIN_PASSWORD"
        )
        # TARGET_DB_USER names whichever role each task Secret provides.
        runtime_secret_args=(
            --from-literal=SOURCE_DB_HOST="$SOURCE_DB_HOST"
            --from-literal=SOURCE_DB_PORT="$SOURCE_DB_PORT"
            --from-literal=SOURCE_DB_NAME="$SOURCE_DB_NAME"
            --from-literal=SOURCE_DB_SCHEMA="$SOURCE_DB_SCHEMA"
            --from-literal=SOURCE_DB_USER="$SOURCE_DB_USER"
            --from-literal=SOURCE_DB_PASSWORD="$SOURCE_DB_PASSWORD"
            --from-literal=TARGET_DB_HOST="$TARGET_DB_HOST"
            --from-literal=TARGET_DB_PORT="$TARGET_DB_PORT"
            --from-literal=TARGET_DB_NAME="$TARGET_DB_NAME"
            --from-literal=TARGET_DB_USER="$TARGET_PUBLISHER_USER"
            --from-literal=TARGET_DB_PASSWORD="$TARGET_PUBLISHER_PASSWORD"
            --from-literal=TARGET_DB_SCHEMA="$TARGET_DB_SCHEMA"
        )
        validator_secret_args=(
            --from-literal=TARGET_DB_HOST="$TARGET_DB_HOST"
            --from-literal=TARGET_DB_PORT="$TARGET_DB_PORT"
            --from-literal=TARGET_DB_NAME="$TARGET_DB_NAME"
            --from-literal=TARGET_DB_USER="$TARGET_VALIDATOR_USER"
            --from-literal=TARGET_DB_PASSWORD="$TARGET_VALIDATOR_PASSWORD"
            --from-literal=TARGET_DB_SCHEMA="$TARGET_DB_SCHEMA"
            --from-literal=DATACONTRACT_POSTGRES_USERNAME="$TARGET_READER_USER"
            --from-literal=DATACONTRACT_POSTGRES_PASSWORD="$TARGET_READER_PASSWORD"
        )
        ensure_secret ukeire-store-admin "${admin_secret_args[@]}"
        ensure_secret ukeire-source-admin "${source_admin_secret_args[@]}"
        ensure_secret ukeire-runtime "${runtime_secret_args[@]}"
        ensure_secret ukeire-validator "${validator_secret_args[@]}"
        "${kubectl_cmd[@]}" -n "$STORE_NAMESPACE" create configmap ukeire-settings \
            --from-literal=TARGET_DB_OWNER_ROLE="$TARGET_DB_OWNER_ROLE" \
            --from-literal=PGCONNECT_TIMEOUT="$PGCONNECT_TIMEOUT" \
            --from-literal=PGOPTIONS="-c statement_timeout=${DB_STATEMENT_TIMEOUT_MS} -c lock_timeout=${DB_LOCK_TIMEOUT_MS}" \
            --from-literal=OPENLINEAGE_URL="$OPENLINEAGE_URL" \
            --dry-run=client -o yaml | "${kubectl_cmd[@]}" -n "$STORE_NAMESPACE" apply -f -
        "${kubectl_cmd[@]}" -n "$STORE_NAMESPACE" apply -f deploy/store-service.yaml
        render_images deploy/store.yaml postgres="$POSTGRES_IMAGE" |
            "${kubectl_cmd[@]}" -n "$STORE_NAMESPACE" apply -f -
        "${kubectl_cmd[@]}" -n "$STORE_NAMESPACE" apply -f deploy/launcher-role.yaml
        "${kubectl_cmd[@]}" -n "$STORE_NAMESPACE" create rolebinding ukeire-launcher \
            --role=ukeire-launcher \
            --serviceaccount="$AIRFLOW_NAMESPACE:$worker_service_account" \
            --dry-run=client -o yaml | "${kubectl_cmd[@]}" -n "$STORE_NAMESPACE" apply -f -
        "${kubectl_cmd[@]}" -n "$STORE_NAMESPACE" rollout status statefulset/ukeire-store --timeout="$STORE_OPERATION_TIMEOUT"
        ;;
    store-init)
        check_bundled_store
        generate_sql=deploy/sql/generate_tpch_source.sql
        prepare_sql=deploy/sql/prepare_tpch_source.sql
        if ! existing_job=$("${kubectl_cmd[@]}" -n "$STORE_NAMESPACE" get job ukeire-init \
            -o name --ignore-not-found); then
            printf 'Cannot inspect initialization Job.\n' >&2
            exit 1
        fi
        if [ -n "$existing_job" ]; then
            if ! state=$(init_job_state); then
                exit 1
            fi
            case "$state" in
                complete)
                    printf 'Store already initialized. Changed initialization inputs require explicit reset.\n'
                    exit 0
                    ;;
                failed)
                    printf 'Initialization failed. Reset disposable Ukeire store before retrying.\n' >&2
                    init_job_logs
                    exit 1
                    ;;
            esac
        else
            for input in "$generate_sql" "$prepare_sql" deploy/init-job.yaml; do
                if [ ! -f "$input" ]; then
                    printf 'Missing initialization input: %s\n' "$input" >&2
                    exit 1
                fi
            done
            "${kubectl_cmd[@]}" -n "$STORE_NAMESPACE" rollout status statefulset/ukeire-store --timeout="$STORE_OPERATION_TIMEOUT"
            "${kubectl_cmd[@]}" -n "$STORE_NAMESPACE" create configmap ukeire-source \
                --from-file=generate_tpch_source.sql="$generate_sql" \
                --from-file=prepare_tpch_source.sql="$prepare_sql" \
                --dry-run=client -o yaml | "${kubectl_cmd[@]}" -n "$STORE_NAMESPACE" apply --server-side -f -
            render_images deploy/init-job.yaml \
                source="$POSTGRES_IMAGE" initialize="$APP_IMAGE" |
                "${kubectl_cmd[@]}" -n "$STORE_NAMESPACE" create -f -
        fi
        init_wait_deadline=$((SECONDS + 330))
        while :; do
            if ! state=$(init_job_state); then
                exit 1
            fi
            case "$state" in
                complete) break ;;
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
        check_bundled_store
        if [ "${CONFIRM_STORE_DELETE:-}" != "$KUBE_CONTEXT:$STORE_NAMESPACE" ]; then
            printf 'Set CONFIRM_STORE_DELETE=%s:%s to delete Ukeire store resources and PVC\n' \
                "$KUBE_CONTEXT" "$STORE_NAMESPACE" >&2
            exit 1
        fi
        "${kubectl_cmd[@]}" -n "$STORE_NAMESPACE" delete job/ukeire-init \
            --ignore-not-found --cascade=foreground --wait=true --timeout="$STORE_OPERATION_TIMEOUT"
        "${kubectl_cmd[@]}" -n "$STORE_NAMESPACE" delete statefulset/ukeire-store \
            --ignore-not-found --cascade=foreground --wait=true --timeout="$STORE_OPERATION_TIMEOUT"
        "${kubectl_cmd[@]}" -n "$STORE_NAMESPACE" delete pvc/data-ukeire-store-0 \
            --ignore-not-found --wait=true --timeout="$STORE_OPERATION_TIMEOUT"
        "${kubectl_cmd[@]}" -n "$STORE_NAMESPACE" delete \
            service/ukeire-store \
            configmap/ukeire-settings configmap/ukeire-source \
            secret/ukeire-store-admin secret/ukeire-source-admin \
            secret/ukeire-runtime secret/ukeire-validator \
            rolebinding/ukeire-launcher role/ukeire-launcher \
            --ignore-not-found
        ;;
    image-load)
        case "$KUBE_CONTEXT" in
            kind-*) kind load docker-image "$APP_IMAGE" --name "${KUBE_CONTEXT#kind-}" ;;
            *) printf 'image-load requires kind context\n' >&2; exit 1 ;;
        esac
        ;;
    dag-deploy)
        check_bundled_store
        : "${DAG_DEPLOY_TIMEOUT:?Set DAG_DEPLOY_TIMEOUT}"
        if [[ ! "$DAG_DEPLOY_TIMEOUT" =~ ^[1-9][0-9]*$ ]]; then
            printf 'DAG_DEPLOY_TIMEOUT must be positive integer seconds.\n' >&2
            exit 1
        fi
        dag_checksum=$(python3 -c \
            'import hashlib, sys; print(hashlib.sha256(sys.stdin.buffer.read()).hexdigest())' \
            < dags/ukeire_orders.py)
        check_airflow_mounts
        check_target_schema
        "${kubectl_cmd[@]}" -n "$AIRFLOW_NAMESPACE" create configmap "$dag_configmap_name" \
            --from-file=.airflowignore=dags/.airflowignore \
            --from-file=ukeire_orders.py=dags/ukeire_orders.py \
            --from-literal=image="$APP_IMAGE" \
            --from-literal=namespace="$STORE_NAMESPACE" \
            --dry-run=client -o yaml | "${kubectl_cmd[@]}" -n "$AIRFLOW_NAMESPACE" apply -f -
        "${kubectl_cmd[@]}" -n "$AIRFLOW_NAMESPACE" rollout status deployment/"$AIRFLOW_RELEASE"-dag-processor --timeout="${DAG_DEPLOY_TIMEOUT}s"
        "${kubectl_cmd[@]}" -n "$AIRFLOW_NAMESPACE" rollout status statefulset/"$AIRFLOW_RELEASE"-worker --timeout="${DAG_DEPLOY_TIMEOUT}s"
        airflow_instance_id=$(airflow_identity ensure)
        check_airflow_discovery
        airflow_exec "deployment/$AIRFLOW_RELEASE-dag-processor" dag-processor \
            python - "$dag_mount_path" "$dag_checksum" "$APP_IMAGE" \
            "$STORE_NAMESPACE" processor "$DAG_DEPLOY_TIMEOUT" \
            < scripts/check_airflow_dag.py
        verify_worker "$airflow_instance_id"
        ;;
    airflow-identity-rotate)
        if [ "${CONFIRM_IDENTITY_ROTATE:-}" != "$KUBE_CONTEXT" ]; then
            printf 'Set CONFIRM_IDENTITY_ROTATE=%s to rotate Airflow identity\n' "$KUBE_CONTEXT" >&2
            exit 1
        fi
        airflow_instance_id=$(airflow_identity rotate)
        printf 'Airflow identity rotated to %s. Verifying worker resolution.\n' \
            "$airflow_instance_id"
        airflow_identity verify "$airflow_instance_id"
        ;;
    airflow-run)
        request='{}'
        if [ -n "${REPORTING_MONTH:-}" ]; then
            request=$(python3 -c '
import json
import sys

print(json.dumps({"reporting_month": sys.argv[1]}))
' "$REPORTING_MONTH")
        fi
        airflow_exec "deployment/$AIRFLOW_RELEASE-dag-processor" dag-processor \
            airflow dags unpause ukeire_orders >/dev/null
        airflow_exec "deployment/$AIRFLOW_RELEASE-dag-processor" dag-processor \
            airflow dags trigger ukeire_orders -c "$request"
        ;;
    source-apply-total-change | source-apply-line-change | source-reset)
        check_bundled_store
        if [ "$(init_job_state)" != complete ]; then
            printf 'Initialize bundled store before changing source data.\n' >&2
            exit 1
        fi
        source_database=$("${kubectl_cmd[@]}" -n "$STORE_NAMESPACE" get secret ukeire-runtime -o json |
            python3 -c '
import base64
import json
import sys

print(base64.b64decode(json.load(sys.stdin)["data"]["SOURCE_DB_NAME"]).decode())
')
        case "$mode" in
            source-apply-total-change) source_sql=deploy/sql/apply_total_change.sql ;;
            source-apply-line-change) source_sql=deploy/sql/apply_line_change.sql ;;
            source-reset) source_sql=deploy/sql/reset_source.sql ;;
        esac
        # Variables inside sh -c expand in store container.
        # shellcheck disable=SC2016
        "${kubectl_cmd[@]}" -n "$STORE_NAMESPACE" exec -i pod/ukeire-store-0 \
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
