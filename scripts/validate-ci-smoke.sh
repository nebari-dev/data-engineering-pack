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
  TIMEOUT=25m
  CLEANUP=true

The script builds chart dependencies, installs the chart with NebariApp disabled
by the values file, waits for Airflow and Marquez workloads, checks service
health from inside the cluster, emits an OpenLineage smoke event, and
uninstalls unless CLEANUP=false.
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
timeout="${TIMEOUT:-25m}"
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
  kubectl -n "${namespace}" rollout status "${kind}/${name}" --timeout="${timeout}"
}

wait_for_job() {
  local name="$1"

  kubectl -n "${namespace}" get "job/${name}" >/dev/null
  kubectl -n "${namespace}" wait --for=condition=complete "job/${name}" --timeout="${timeout}"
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

helm_upgrade_chart() {
  helm upgrade --install "${release}" . \
    --namespace "${namespace}" \
    --timeout "${timeout}" \
    "${value_args[@]}" \
    "${extra_args[@]}" \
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

trap on_exit EXIT

helm repo add apache-airflow https://airflow.apache.org >/dev/null 2>&1 || true
helm repo add bitnami https://charts.bitnami.com/bitnami >/dev/null 2>&1 || true
helm dependency build charts/marquez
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
wait_for_airflow_jobs
wait_for_workloads

check_airflow_health
NAMESPACE="${namespace}" RELEASE_NAME="${release}" ./scripts/emit-openlineage-smoke.sh
check_marquez_web

echo "CI smoke validation completed successfully for ${release} in ${namespace}."
