#!/usr/bin/env bash
set -euo pipefail

usage() {
  cat <<'EOF'
Validate nebari-data-engineering-pack against a real Nebari/NIC cluster.

Required:
  NEBARI_BASE_DOMAIN=<base-domain>

Useful overrides:
  NAMESPACE=data-engineering
  RELEASE_NAME=data-eng
  VALUES_FILES="values-nebari.yaml"
  MARQUEZ_POSTGRES_PASSWORD=<password>
  ARTIFACT_DIR=/tmp/nebari-pack-validation/e2e
  SKIP_PREFLIGHT=true
  KEEP_INSTALLED=true
  DELETE_PVCS=true
  FORCE_NEBARIAPP_FINALIZER_CLEANUP=true

The script installs from the current working tree, validates browser access
through Nebari auth with Playwright, emits an OpenLineage smoke event, validates
lineage in Marquez, performs a harmless Helm upgrade, validates again, and then
uninstalls unless KEEP_INSTALLED=true.
EOF
}

if [[ "${1:-}" == "-h" || "${1:-}" == "--help" ]]; then
  usage
  exit 0
fi

base_domain="${NEBARI_BASE_DOMAIN:-}"
if [[ -z "${base_domain}" ]]; then
  usage >&2
  exit 2
fi

namespace="${NAMESPACE:-data-engineering}"
release="${RELEASE_NAME:-data-eng}"
values_files="${VALUES_FILES:-values-nebari.yaml}"
marquez_password="${MARQUEZ_POSTGRES_PASSWORD:-test-postgres-password}"
timeout="${HELM_TIMEOUT:-15m}"
uninstall_timeout="${HELM_UNINSTALL_TIMEOUT:-5m}"
artifact_dir="${ARTIFACT_DIR:-/tmp/nebari-pack-validation/e2e}"
keep_installed="${KEEP_INSTALLED:-false}"
delete_pvcs="${DELETE_PVCS:-false}"
force_finalizer_cleanup="${FORCE_NEBARIAPP_FINALIZER_CLEANUP:-false}"
skip_preflight="${SKIP_PREFLIGHT:-false}"

value_args=()
for values_file in ${values_files}; do
  value_args+=("-f" "${values_file}")
done

base_set_args=(
  "--set" "global.nebari.baseDomain=${base_domain}"
  "--set" "marquez.postgresql.auth.password=${marquez_password}"
)

require_command() {
  command -v "$1" >/dev/null || {
    echo "Missing required command: $1" >&2
    exit 2
  }
}

wait_for_nebariapp_delete() {
  local app
  app="$1"
  if kubectl -n "${namespace}" get "${app}" >/dev/null 2>&1; then
    kubectl -n "${namespace}" wait --for=delete "${app}" --timeout="${uninstall_timeout}"
  fi
}

patch_nebariapp_finalizers() {
  mapfile -t apps < <(
    kubectl -n "${namespace}" get nebariapp \
      -l "app.kubernetes.io/instance=${release}" \
      -o name 2>/dev/null || true
  )

  for app in "${apps[@]}"; do
    kubectl -n "${namespace}" patch "${app}" --type=merge -p '{"metadata":{"finalizers":[]}}'
  done
}

uninstall_release() {
  if ! helm -n "${namespace}" status "${release}" >/dev/null 2>&1; then
    return
  fi

  if ! helm uninstall "${release}" --namespace "${namespace}" --wait --timeout "${uninstall_timeout}"; then
    if [[ "${force_finalizer_cleanup}" != "true" ]]; then
      echo "Helm uninstall failed. Set FORCE_NEBARIAPP_FINALIZER_CLEANUP=true to clear stuck local NebariApp finalizers." >&2
      exit 1
    fi
    patch_nebariapp_finalizers
  fi

  wait_for_nebariapp_delete "nebariapp/${release}-nebari-data-engineering-pack-airflow" || true
  wait_for_nebariapp_delete "nebariapp/${release}-nebari-data-engineering-pack-marquez" || true
}

wait_for_ready() {
  kubectl -n "${namespace}" rollout status "deployment/${release}-api-server" --timeout="${timeout}"
  kubectl -n "${namespace}" rollout status "deployment/${release}-scheduler" --timeout="${timeout}"
  kubectl -n "${namespace}" rollout status "deployment/${release}-dag-processor" --timeout="${timeout}"
  kubectl -n "${namespace}" rollout status "statefulset/${release}-worker" --timeout="${timeout}"
  kubectl -n "${namespace}" rollout status "statefulset/${release}-triggerer" --timeout="${timeout}"
  kubectl -n "${namespace}" rollout status "deployment/${release}-nebari-data-engineering-pack-marquez" --timeout="${timeout}"
  kubectl -n "${namespace}" rollout status "deployment/${release}-nebari-data-engineering-pack-marquez-web" --timeout="${timeout}"
  kubectl -n "${namespace}" wait \
    --for=condition=Ready "nebariapp/${release}-nebari-data-engineering-pack-airflow" \
    --timeout="${timeout}"
  kubectl -n "${namespace}" wait \
    --for=condition=Ready "nebariapp/${release}-nebari-data-engineering-pack-marquez" \
    --timeout="${timeout}"
}

validate_browser_and_lineage() {
  local pass_name
  pass_name="$1"

  NAMESPACE="${namespace}" \
  RELEASE_NAME="${release}" \
  ./scripts/emit-openlineage-smoke.sh

  EXPECT_MARQUEZ_TEXT=nebari_pack_smoke \
  NEBARI_BASE_DOMAIN="${base_domain}" \
  NAMESPACE="${namespace}" \
  ARTIFACT_DIR="${artifact_dir}/${pass_name}" \
  ./scripts/validate-nebari-browser.cjs
}

require_command helm
require_command kubectl
require_command node

if [[ "${skip_preflight}" != "true" ]]; then
  kubectl get crd nebariapps.reconcilers.nebari.dev >/dev/null
  kubectl -n kube-system rollout status deployment/coredns --timeout=2m
  kubectl -n nebari-operator-system rollout status deployment/nebari-operator-controller-manager --timeout=2m
fi

kubectl create namespace "${namespace}" --dry-run=client -o yaml | kubectl apply -f -
kubectl label namespace "${namespace}" nebari.dev/managed=true --overwrite

helm dependency build .

uninstall_release

helm upgrade --install "${release}" . \
  --namespace "${namespace}" \
  "${value_args[@]}" \
  "${base_set_args[@]}" \
  --wait \
  --timeout "${timeout}"

wait_for_ready
validate_browser_and_lineage "install"

helm upgrade "${release}" . \
  --namespace "${namespace}" \
  "${value_args[@]}" \
  "${base_set_args[@]}" \
  --set nebariapp.airflow.landingPage.priority=10 \
  --wait \
  --timeout "${timeout}"

wait_for_ready
validate_browser_and_lineage "upgrade"

if [[ "${keep_installed}" != "true" ]]; then
  uninstall_release
  if [[ "${delete_pvcs}" == "true" ]]; then
    kubectl -n "${namespace}" delete pvc \
      -l "app.kubernetes.io/instance=${release}" \
      --ignore-not-found
  fi
fi

echo "E2E validation completed successfully. Artifacts: ${artifact_dir}"
