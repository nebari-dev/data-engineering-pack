#!/usr/bin/env bash
set -euo pipefail

usage() {
  cat <<'EOF'
Run a CI-safe smoke deployment without Nebari/NIC.

Useful overrides:
  NAMESPACE=data-engineering-smoke
  RELEASE_NAME=data-eng
  VALUES_FILES="values-ci-smoke.yaml"
  HELM_EXTRA_ARGS="--set key=value ..."
  TIMEOUT=15m
  CLEANUP=true
  VALIDATE_MARQUEZ_MIGRATION=true
  MARQUEZ_MIGRATION_RUN_ID=ci-<timestamp>

The script builds chart dependencies, installs the chart with NebariApp disabled
by the values file, waits for Airflow and Marquez workloads, checks service
health from inside the cluster, emits an OpenLineage smoke event, validates the
controlled Marquez migration Job path, and uninstalls unless CLEANUP=false.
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
timeout="${TIMEOUT:-15m}"
cleanup_enabled="${CLEANUP:-true}"
validate_marquez_migration="${VALIDATE_MARQUEZ_MIGRATION:-true}"
marquez_migration_run_id="${MARQUEZ_MIGRATION_RUN_ID:-ci-$(date -u +%H%M%S)}"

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

wait_for_resource() {
  local kind="$1"
  local name="$2"

  if kubectl -n "${namespace}" get "${kind}/${name}" >/dev/null 2>&1; then
    kubectl -n "${namespace}" rollout status "${kind}/${name}" --timeout="${timeout}"
  fi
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
    python - "${release}-nebari-data-engineering-pack-marquez-web" <<'PY'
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

helm_upgrade_chart() {
  helm upgrade --install "${release}" . \
    --namespace "${namespace}" \
    --wait \
    --timeout "${timeout}" \
    "${value_args[@]}" \
    "${extra_args[@]}" \
    "$@"
}

wait_for_workloads() {
  wait_for_resource deployment "${release}-api-server"
  wait_for_resource deployment "${release}-scheduler"
  wait_for_resource deployment "${release}-dag-processor"
  wait_for_resource statefulset "${release}-worker"
  wait_for_resource statefulset "${release}-triggerer"
  wait_for_resource deployment "${release}-nebari-data-engineering-pack-marquez"
  wait_for_resource deployment "${release}-nebari-data-engineering-pack-marquez-web"
  wait_for_resource statefulset "${release}-nebari-data-engineering-pack-marquez-pg"
}

validate_marquez_migration_flow() {
  if [[ "${validate_marquez_migration}" != "true" ]]; then
    return
  fi

  if (( ${#marquez_migration_run_id} > 20 )); then
    echo "MARQUEZ_MIGRATION_RUN_ID must be 20 characters or fewer so the rendered Job name is predictable." >&2
    exit 2
  fi
  if [[ ! "${marquez_migration_run_id}" =~ ^[A-Za-z0-9]([-A-Za-z0-9_.]*[A-Za-z0-9])?$ ]]; then
    echo "MARQUEZ_MIGRATION_RUN_ID must be a Kubernetes label-safe value." >&2
    exit 2
  fi

  helm_upgrade_chart \
    --wait-for-jobs \
    --set marquez.api.migrateOnStartup=false \
    --set marquez.migrationJob.enabled=true \
    --set "marquez.migrationJob.runId=${marquez_migration_run_id}"

  local migration_job
  migration_job="$(kubectl -n "${namespace}" get job \
    -l "app.kubernetes.io/component=marquez-migration,nebari.dev/migration-run-id=${marquez_migration_run_id}" \
    -o jsonpath='{.items[0].metadata.name}')"
  if [[ -z "${migration_job}" ]]; then
    echo "Could not find Marquez migration Job for runId=${marquez_migration_run_id}" >&2
    exit 1
  fi

  kubectl -n "${namespace}" wait --for=condition=complete "job/${migration_job}" --timeout="${timeout}"
  kubectl -n "${namespace}" logs "job/${migration_job}" --tail=80

  wait_for_workloads
  check_marquez_web
  OPENLINEAGE_RUN_ID="$(cat /proc/sys/kernel/random/uuid)" \
    NAMESPACE="${namespace}" \
    RELEASE_NAME="${release}" \
    ./scripts/emit-openlineage-smoke.sh
}

require_command helm
require_command kubectl

trap cleanup EXIT

helm repo add apache-airflow https://airflow.apache.org >/dev/null 2>&1 || true
helm dependency build .

kubectl create namespace "${namespace}" --dry-run=client -o yaml | kubectl apply -f -

value_args=()
for values_file in ${values_files}; do
  value_args+=("-f" "${values_file}")
done

extra_args=()
if [[ -n "${helm_extra_args}" ]]; then
  read -r -a extra_args <<< "${helm_extra_args}"
fi

helm_upgrade_chart
wait_for_workloads

check_airflow_health
NAMESPACE="${namespace}" RELEASE_NAME="${release}" ./scripts/emit-openlineage-smoke.sh
check_marquez_web
validate_marquez_migration_flow

echo "CI smoke validation completed successfully for ${release} in ${namespace}."
