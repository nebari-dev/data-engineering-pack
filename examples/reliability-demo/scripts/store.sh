#!/usr/bin/env bash
set -euo pipefail

demo_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
namespace="${STORE_NAMESPACE:-reliability-demo}"
context="${KUBE_CONTEXT:?Set KUBE_CONTEXT to target Kubernetes context}"
owner_password="${STORE_OWNER_PASSWORD:-reliability_owner}"
reader_password="${STORE_READER_PASSWORD:-superset_reader}"

kubectl_cmd() {
  kubectl --context "${context}" "$@"
}

store_pod() {
  kubectl_cmd -n "${namespace}" get pod \
    -l app.kubernetes.io/name=reliability-store \
    -o jsonpath='{.items[0].metadata.name}'
}

psql_file() {
  local file="$1"
  local pod
  local remote_file

  pod="$(store_pod)"
  remote_file="/tmp/$(basename "${file}")"
  kubectl_cmd -n "${namespace}" cp "${file}" "${pod}:${remote_file}"
  kubectl_cmd -n "${namespace}" exec "${pod}" -- \
    psql -q -U reliability_owner -d reliability -v ON_ERROR_STOP=1 -f "${remote_file}"
}

psql_stdout_file() {
  local file="$1"
  local pod
  local remote_file

  pod="$(store_pod)"
  remote_file="/tmp/$(basename "${file}")"
  kubectl_cmd -n "${namespace}" cp "${file}" "${pod}:${remote_file}" >/dev/null
  kubectl_cmd -n "${namespace}" exec "${pod}" -- \
    psql -qAt -U reliability_owner -d reliability -v ON_ERROR_STOP=1 -f "${remote_file}"
}

case "${1:-}" in
  up)
    kubectl_cmd create namespace "${namespace}" --dry-run=client -o yaml \
      | kubectl_cmd apply -f -
    kubectl_cmd -n "${namespace}" create secret generic reliability-store-credentials \
      --from-literal=owner-password="${owner_password}" \
      --from-literal=reader-password="${reader_password}" \
      --dry-run=client -o yaml \
      | kubectl_cmd apply -f -
    kubectl_cmd -n "${namespace}" apply -f "${demo_dir}/deploy/store.yaml"
    kubectl_cmd -n "${namespace}" rollout status statefulset/reliability-store --timeout=180s
    ;;
  load-baseline)
    rm -f "${demo_dir}/dashboard/state.json"
    pod="$(store_pod)"
    kubectl_cmd -n "${namespace}" cp "${demo_dir}/data/reliability-demo.dump" "${pod}:/tmp/reliability-demo.dump"
    kubectl_cmd -n "${namespace}" cp "${demo_dir}/sql/reliability_contract.sql" "${pod}:/tmp/reliability_contract.sql"
    psql_file "${demo_dir}/sql/reset_before_restore.sql"
    kubectl_cmd -n "${namespace}" exec "${pod}" -- \
      pg_restore --exit-on-error --no-owner -U reliability_owner -d reliability /tmp/reliability-demo.dump
    kubectl_cmd -n "${namespace}" exec "${pod}" -- \
      env PGOPTIONS="-c reliability_demo.owner_password=${owner_password} -c reliability_demo.reader_password=${reader_password}" \
      psql -q -U reliability_owner -d reliability -v ON_ERROR_STOP=1 -f /tmp/reliability_contract.sql
    psql_file "${demo_dir}/sql/load_baseline.sql"
    ;;
  simulate-good)
    rm -f "${demo_dir}/dashboard/state.json"
    psql_file "${demo_dir}/sql/simulate_good.sql"
    ;;
  simulate-bad)
    rm -f "${demo_dir}/dashboard/state.json"
    psql_file "${demo_dir}/sql/simulate_bad.sql"
    ;;
  status)
    psql_file "${demo_dir}/sql/status.sql"
    ;;
  dashboard-state)
    psql_stdout_file "${demo_dir}/sql/dashboard_state.sql"
    ;;
  delete)
    if [[ "${CONFIRM:-}" != "${namespace}" ]]; then
      printf 'To delete namespace %s in context %s, set CONFIRM=%s.\n' \
        "${namespace}" "${context}" "${namespace}" >&2
      exit 2
    fi
    rm -f "${demo_dir}/dashboard/state.json"
    kubectl_cmd delete namespace "${namespace}"
    ;;
  *)
    echo "Usage: $0 {up|load-baseline|simulate-good|simulate-bad|status|dashboard-state|delete}" >&2
    exit 2
    ;;
esac
