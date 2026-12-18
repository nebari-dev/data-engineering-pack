#!/usr/bin/env bash
set -euo pipefail

usage() {
  cat <<'EOF'
Run CI smoke deployment without Nebari/NIC.

Useful overrides:
  NAMESPACE=data-engineering-smoke
  RELEASE_NAME=data-eng
  VALUES_FILES="values-ci-smoke.yaml"
  HELM_EXTRA_ARGS="--set key=value ..."
  OPENLINEAGE_NAMESPACE=<Airflow configured namespace>
  TIMEOUT_SECONDS=600
  CLEANUP=true

Script builds chart dependencies, installs chart with NebariApp disabled,
waits for Airflow and Marquez workloads, checks PostgreSQL and service health,
emits sample dataset lineage, runs sample Airflow DAG, verifies DAG lineage
in Marquez, and uninstalls unless CLEANUP=false.
EOF
}

if [[ "${1:-}" == "-h" || "${1:-}" == "--help" ]]; then
  usage
  exit 0
fi

namespace="${NAMESPACE:-data-engineering-smoke}"
release="${RELEASE_NAME:-data-eng}"
values_files="${VALUES_FILES:-values-ci-smoke.yaml}"
helm_extra_args="${HELM_EXTRA_ARGS:-}"
timeout_seconds="${TIMEOUT_SECONDS:-600}"
if [[ ! "${timeout_seconds}" =~ ^[1-9][0-9]*$ ]]; then
  echo "TIMEOUT_SECONDS must be a positive integer" >&2
  exit 2
fi
timeout="${timeout_seconds}s"
cleanup_enabled="${CLEANUP:-true}"

require_command() {
  command -v "$1" >/dev/null || {
    echo "Missing required command: $1" >&2
    exit 2
  }
}

cleanup() {
  if [[ "${cleanup_enabled}" != "true" ]]; then
    return
  fi
  helm -n "${namespace}" uninstall "${release}" --wait --timeout=5m >/dev/null 2>&1 || true
  kubectl delete namespace "${namespace}" --ignore-not-found --timeout=5m >/dev/null 2>&1 || true
}

dump_diagnostics() {
  echo "::group::CI smoke diagnostics"
  kubectl get pods -A -o wide || true
  kubectl describe nodes || true
  kubectl -n "${namespace}" get all,pvc -o wide || true
  kubectl -n "${namespace}" get events --sort-by=.lastTimestamp || true
  kubectl -n "${namespace}" describe pods || true
  kubectl -n "${namespace}" logs -l tier=airflow --all-containers --tail=120 || true
  kubectl -n "${namespace}" logs -l app.kubernetes.io/component=marquez --all-containers --tail=120 || true
  kubectl -n "${namespace}" logs -l app.kubernetes.io/name=marquez-postgresql --all-containers --tail=120 || true
  kubectl -n "${namespace}" logs "job/${release}-run-airflow-migrations" --all-containers --tail=120 || true
  kubectl -n "${namespace}" logs "job/${release}-create-user" --all-containers --tail=120 || true
  echo "::endgroup::"
}

on_exit() {
  local status=$?
  if (( status != 0 )); then
    dump_diagnostics
  fi
  cleanup
  exit "${status}"
}

wait_for_resource() {
  local kind="$1"
  local name="$2"

  kubectl -n "${namespace}" get "${kind}/${name}" >/dev/null
  check_wait_health
  until kubectl -n "${namespace}" rollout status "${kind}/${name}" --timeout=10s; do
    check_wait_health
    if [[ "${kind}" == deployment ]] && [[ "$(kubectl -n "${namespace}" get "${kind}/${name}" \
      -o jsonpath='{.status.conditions[?(@.type=="Progressing")].reason}')" == ProgressDeadlineExceeded ]]; then
      echo "Deployment ${name} exceeded its progress deadline" >&2
      exit 1
    fi
  done
}

wait_for_job() {
  local name="$1"

  kubectl -n "${namespace}" get "job/${name}" >/dev/null
  check_wait_health
  until kubectl -n "${namespace}" wait --for=condition=complete "job/${name}" --timeout=10s; do
    check_wait_health
    if [[ "$(kubectl -n "${namespace}" get "job/${name}" \
      -o jsonpath='{.status.conditions[?(@.type=="Failed")].status}')" == True ]]; then
      echo "Job ${name} failed" >&2
      exit 1
    fi
  done
}

check_wait_health() {
  local pressure
  pressure="$(kubectl get nodes -o json | jq -r '
    .items[] | .metadata.name as $name | .status.conditions[] |
    select((.type == "DiskPressure" or .type == "MemoryPressure" or .type == "PIDPressure") and .status == "True") |
    "\($name): \(.type)"')"
  if [[ -n "${pressure}" ]]; then
    echo "Cluster cannot sustain the smoke deployment: ${pressure}" >&2
    exit 1
  fi
  if (( SECONDS >= deadline )); then
    echo "Smoke deployment did not become ready within ${timeout_seconds}s" >&2
    exit 1
  fi
}

check_bundled_postgresql() {
  local values component database tag result version superuser
  values="$(helm -n "${namespace}" get values "${release}" --all -o json)"
  for component in airflow marquez; do
    if [[ "$(jq -r --arg component "${component}" '.[$component].postgresql.enabled' <<< "${values}")" != true ]]; then
      continue
    fi
    database="${release}-postgresql"
    if [[ "${component}" == marquez ]]; then
      database="${release}-marquez-postgresql"
    fi
    tag="$(jq -er --arg component "${component}" '.[$component].postgresql.image.tag' <<< "${values}")"
    result="$(kubectl -n "${namespace}" exec "statefulset/${database}" -c postgresql -- sh -ec '
      if [ -n "${POSTGRES_PASSWORD_FILE:-}" ]; then
        POSTGRES_PASSWORD="$(cat "$POSTGRES_PASSWORD_FILE")"
      fi
      PGPASSWORD="${POSTGRES_PASSWORD:-}" psql -XAtw -F " " -v ON_ERROR_STOP=1 \
        -h "$1" -p "$POSTGRESQL_PORT_NUMBER" -U "${POSTGRES_USER:-postgres}" \
        -d "${POSTGRES_DB:-${POSTGRES_DATABASE:-postgres}}" -c "$2"
    ' sh "${database}" "SELECT split_part(current_setting('server_version'), ' ', 1), rolsuper
                        FROM pg_roles WHERE rolname = current_user")"
    read -r version superuser <<< "${result}"
    if [[ "${version}" != "${tag%%-*}" ]]; then
      echo "${database} reported PostgreSQL ${version}, expected ${tag%%-*}" >&2
      return 1
    fi
    if [[ "${component}" == marquez && "${superuser}" != f ]]; then
      echo "Marquez PostgreSQL login must be a non-superuser" >&2
      return 1
    fi
    echo "${database} verified PostgreSQL ${version}"
  done
}

check_airflow_health() {
  kubectl -n "${namespace}" exec -i "deploy/${release}-api-server" -c api-server -- \
    python - <<'PY'
import json
import urllib.request

with urllib.request.urlopen("http://localhost:8080/api/v2/monitor/health", timeout=30) as resp:
    raw_body = resp.read().decode()
    if resp.status != 200:
        raise SystemExit(f"unexpected Airflow health status {resp.status}")
    body = json.loads(raw_body)
    unhealthy = {
        name: details
        for name, details in body.items()
        if isinstance(details, dict) and details.get("status") != "healthy"
    }
    if unhealthy:
        raise SystemExit(f"unhealthy Airflow components: {unhealthy}")
    print(json.dumps({"status": "ok", "airflow": body}, sort_keys=True))
PY
}

check_marquez_web() {
  kubectl -n "${namespace}" exec -i "deploy/${release}-api-server" -c api-server -- \
    python - "${release}-marquez-web" <<'PY'
import sys
import urllib.request

service = sys.argv[1]
with urllib.request.urlopen(f"http://{service}:80/", timeout=30) as resp:
    body = resp.read(512).decode(errors="replace")
    if resp.status != 200:
        raise SystemExit(f"unexpected Marquez Web status {resp.status}")
    if "Marquez" not in body and "DataOps" not in body and "<!doctype" not in body.lower():
        raise SystemExit("Marquez Web response did not look like HTML")
    print({"status": "ok", "service": service})
PY
}

marquez_pod_uids() {
  kubectl -n "${namespace}" get pods \
    -l "app.kubernetes.io/instance=${release},app.kubernetes.io/component=marquez" -o json |
    jq -r '[.items[] | select(.metadata.deletionTimestamp == null) | .metadata.uid] | sort | join(",")'
}

# Marquez reads config.yml only at startup, so its pod must be replaced when
# the config changes and kept when an upgrade changes nothing.
check_marquez_config_rollout() {
  local before
  before="$(marquez_pod_uids)"

  helm_upgrade_chart
  wait_for_resource deployment "${release}-marquez"
  if [[ "$(marquez_pod_uids)" != "${before}" ]]; then
    echo "Marquez pod was replaced by an unchanged upgrade" >&2
    exit 1
  fi

  helm_upgrade_chart --set marquez.marquez.dbRetention.enabled=true
  wait_for_resource deployment "${release}-marquez"
  if [[ "$(marquez_pod_uids)" == "${before}" ]]; then
    echo "Marquez pod was not replaced after its config changed" >&2
    exit 1
  fi
  echo "Marquez pod kept after an unchanged upgrade and replaced after a config change."
}

helm_upgrade_chart() {
  if (( ${#extra_args[@]} > 0 )); then
    set -- "${extra_args[@]}" "$@"
  fi
  helm upgrade --install "${release}" . \
    --namespace "${namespace}" \
    --timeout "${timeout}" \
    "${value_args[@]}" \
    "$@"
}

wait_for_airflow_jobs() {
  wait_for_job "${release}-run-airflow-migrations"
  wait_for_job "${release}-create-user"
}

wait_for_workloads() {
  wait_for_resource deployment "${release}-api-server"
  wait_for_resource deployment "${release}-scheduler"
  wait_for_resource deployment "${release}-dag-processor"
  wait_for_resource statefulset "${release}-worker"
  wait_for_resource statefulset "${release}-triggerer"
  wait_for_resource deployment "${release}-marquez"
  wait_for_resource deployment "${release}-marquez-web"
  wait_for_resource statefulset "${release}-marquez-postgresql"
}

require_command helm
require_command kubectl
require_command jq

trap on_exit EXIT

bash scripts/build-chart-dependencies.sh

kubectl create namespace "${namespace}" --dry-run=client -o yaml | kubectl apply -f -

value_args=()
for values_file in ${values_files}; do
  value_args+=("-f" "${values_file}")
done

extra_args=()
if [[ -n "${helm_extra_args}" ]]; then
  read -r -a extra_args <<< "${helm_extra_args}"
fi

deadline=$((SECONDS + timeout_seconds))
helm_upgrade_chart
wait_for_airflow_jobs
wait_for_workloads

check_bundled_postgresql
check_airflow_health
NAMESPACE="${namespace}" RELEASE_NAME="${release}" ./scripts/emit-openlineage-smoke.sh
lineage_namespace="${OPENLINEAGE_NAMESPACE:-}"
if [[ -z "${lineage_namespace}" ]]; then
  lineage_namespace="$(kubectl -n "${namespace}" exec "deploy/${release}-api-server" -c api-server -- \
    airflow config get-value openlineage namespace)"
fi
remaining_seconds=$((deadline - SECONDS))
if (( remaining_seconds <= 0 )); then
  echo "Smoke validation exceeded ${timeout_seconds}s before DAG validation" >&2
  exit 1
fi
NAMESPACE="${namespace}" RELEASE_NAME="${release}" \
  OPENLINEAGE_NAMESPACE="${lineage_namespace}" TIMEOUT_SECONDS="${remaining_seconds}" \
  ./scripts/validate-airflow-dag-lineage.sh
check_marquez_web
check_marquez_config_rollout

echo "CI smoke validation completed successfully for ${release} in ${namespace}."
