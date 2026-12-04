#!/usr/bin/env bash
set -euo pipefail

usage() {
  cat <<'EOF'
Validate that Airflow emits OpenLineage from a real DAG run.

Useful overrides:
  NAMESPACE=data-engineering
  RELEASE_NAME=data-eng
  DAG_FILE=examples/airflow-dags/openlineage_smoke.py
  DAG_ID=openlineage_smoke
  OPENLINEAGE_NAMESPACE=data-platform
  MARQUEZ_SERVICE=<release>-marquez
  TIMEOUT_SECONDS=600

This script is intended for local E2E validation. It copies the sample DAG into
the running Airflow pods, triggers it, waits for success, and verifies that
Marquez received lineage for that DAG.
EOF
}

if [[ "${1:-}" == "-h" || "${1:-}" == "--help" ]]; then
  usage
  exit 0
fi

namespace="${NAMESPACE:-data-engineering}"
release="${RELEASE_NAME:-data-eng}"
dag_file="${DAG_FILE:-examples/airflow-dags/openlineage_smoke.py}"
dag_id="${DAG_ID:-openlineage_smoke}"
openlineage_namespace="${OPENLINEAGE_NAMESPACE:-data-platform}"
marquez_service="${MARQUEZ_SERVICE:-${release}-marquez}"
timeout_seconds="${TIMEOUT_SECONDS:-600}"
if [[ ! "${timeout_seconds}" =~ ^[1-9][0-9]*$ ]]; then
  echo "TIMEOUT_SECONDS must be a positive integer" >&2
  exit 2
fi
deadline=$((SECONDS + timeout_seconds))
target_path="${AIRFLOW_DAG_TARGET_PATH:-/opt/airflow/dags/$(basename "${dag_file}")}"
run_id="${AIRFLOW_DAG_RUN_ID:-nebari-pack-lineage-$(date -u +%Y%m%dT%H%M%SZ)}"

require_command() {
  command -v "$1" >/dev/null || {
    echo "Missing required command: $1" >&2
    exit 2
  }
}

pod_for_component() {
  local component
  component="$1"
  kubectl -n "${namespace}" get pods \
    -l "release=${release},tier=airflow,component=${component}" \
    --field-selector=status.phase=Running \
    -o jsonpath='{.items[0].metadata.name}'
}

copy_dag_to_component() {
  local component container pod
  component="$1"
  container="$2"
  pod="$(pod_for_component "${component}")"
  if [[ -z "${pod}" ]]; then
    echo "Could not find Airflow ${component} pod for release ${release}" >&2
    exit 1
  fi

  kubectl -n "${namespace}" exec "${pod}" -c "${container}" -- mkdir -p "$(dirname "${target_path}")"
  kubectl -n "${namespace}" cp "${dag_file}" "${pod}:${target_path}" -c "${container}"
}

airflow_cli() {
  kubectl -n "${namespace}" exec "deploy/${release}-api-server" -c api-server -- airflow "$@"
}

wait_for_rollout() {
  local remaining_seconds
  remaining_seconds=$((deadline - SECONDS))
  if (( remaining_seconds <= 0 )); then
    echo "Timed out waiting for Airflow workloads" >&2
    exit 1
  fi
  kubectl -n "${namespace}" rollout status "$1" --timeout="${remaining_seconds}s"
}

reserialize_dags() {
  # Airflow's DAG processor can take several minutes to notice files copied
  # into running pods. Reserialize forces the smoke DAG into the metadata DB so
  # the validation can trigger it deterministically.
  airflow_cli dags reserialize >/dev/null
}

wait_for_dag_import() {
  until airflow_cli dags list 2>/dev/null | grep -Eq "(^|[[:space:]])${dag_id}([[:space:]]|$)"; do
    if (( SECONDS >= deadline )); then
      echo "Timed out waiting for Airflow to import DAG ${dag_id}" >&2
      airflow_cli dags list || true
      exit 1
    fi
    sleep 10
  done
}

wait_for_dag_success() {
  local state

  until false; do
    state="$(airflow_cli dags state "${dag_id}" "${run_id}" 2>/dev/null | tail -n 1 | tr -d '\r' || true)"
    if [[ "${state}" == "success" ]]; then
      return
    fi
    if [[ "${state}" == "failed" ]]; then
      echo "DAG ${dag_id} run ${run_id} failed" >&2
      airflow_cli tasks states-for-dag-run "${dag_id}" "${run_id}" || true
      exit 1
    fi
    if (( SECONDS >= deadline )); then
      echo "Timed out waiting for DAG ${dag_id} run ${run_id}; last state: ${state:-unknown}" >&2
      airflow_cli dags list-runs -d "${dag_id}" || true
      airflow_cli tasks states-for-dag-run "${dag_id}" "${run_id}" || true
      exit 1
    fi
    sleep 10
  done
}

verify_marquez_lineage() {
  until kubectl -n "${namespace}" exec -i "deploy/${release}-api-server" -c api-server -- \
    python - "${marquez_service}" "${openlineage_namespace}" "${dag_id}" "${run_id}" \
    < "$(dirname "${BASH_SOURCE[0]}")/check-marquez-airflow-run.py"; do
    if (( SECONDS >= deadline )); then
      echo "Timed out waiting for Marquez lineage from DAG ${dag_id} run ${run_id}" >&2
      exit 1
    fi
    sleep 10
  done
}

require_command kubectl

if [[ ! -f "${dag_file}" ]]; then
  echo "DAG file not found: ${dag_file}" >&2
  exit 2
fi

wait_for_rollout "deployment/${release}-api-server"
wait_for_rollout "deployment/${release}-dag-processor"
wait_for_rollout "deployment/${release}-scheduler"
wait_for_rollout "statefulset/${release}-worker"

copy_dag_to_component api-server api-server
copy_dag_to_component dag-processor dag-processor
copy_dag_to_component scheduler scheduler
copy_dag_to_component worker worker

reserialize_dags
wait_for_dag_import
airflow_cli dags unpause "${dag_id}"
airflow_cli dags trigger "${dag_id}" --run-id "${run_id}"
wait_for_dag_success
verify_marquez_lineage
