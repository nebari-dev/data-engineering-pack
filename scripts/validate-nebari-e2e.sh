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
  HELM_EXTRA_ARGS="--set key=value ..."
  KEYCLOAK_USERNAME=<test-user>
  KEYCLOAK_PASSWORD=<test-password>
  MARQUEZ_POSTGRES_PASSWORD=<password>
  ARTIFACT_DIR=/tmp/nebari-pack-validation/e2e
  SKIP_PREFLIGHT=true
  KEEP_INSTALLED=true
  DELETE_PVCS=true
  FORCE_NEBARIAPP_FINALIZER_CLEANUP=true
  AIRFLOW_USERNAME=<username>
  AIRFLOW_PASSWORD=<password>
  VALIDATE_DAG_LINEAGE=true
  EXPECT_LANDING_HEALTHY=false

The script installs from the current working tree, validates browser access
through Nebari auth with Playwright, emits an OpenLineage smoke event, validates
lineage in Marquez, performs a harmless Helm upgrade, validates again, and then
uninstalls unless KEEP_INSTALLED=true.
Set KEYCLOAK_USERNAME and KEYCLOAK_PASSWORD to an unprivileged test user with
access to the routed apps.
Set AIRFLOW_USERNAME and AIRFLOW_PASSWORD when the target Airflow deployment
should be validated past its own login screen.
Set VALIDATE_DAG_LINEAGE=true to also copy the sample DAG into Airflow, trigger
it, and assert that Airflow-emitted lineage reaches Marquez.
Set EXPECT_LANDING_HEALTHY=false only when intentionally validating an install
where Launchpad health checks are disabled or still converging externally.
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
helm_extra_args="${HELM_EXTRA_ARGS:-}"
marquez_password="${MARQUEZ_POSTGRES_PASSWORD:-test-postgres-password}"
timeout="${HELM_TIMEOUT:-15m}"
uninstall_timeout="${HELM_UNINSTALL_TIMEOUT:-5m}"
artifact_dir="${ARTIFACT_DIR:-/tmp/nebari-pack-validation/e2e}"
keep_installed="${KEEP_INSTALLED:-false}"
delete_pvcs="${DELETE_PVCS:-false}"
force_finalizer_cleanup="${FORCE_NEBARIAPP_FINALIZER_CLEANUP:-false}"
skip_preflight="${SKIP_PREFLIGHT:-false}"
validate_dag_lineage="${VALIDATE_DAG_LINEAGE:-false}"

value_args=()
for values_file in ${values_files}; do
  value_args+=("-f" "${values_file}")
done

extra_args=()
if [[ -n "${helm_extra_args}" ]]; then
  read -r -a extra_args <<< "${helm_extra_args}"
fi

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
  wait_for_nebariapp_delete "nebariapp/${release}-nebari-data-engineering-pack-marquez-api" || true
}

delete_release_pvcs() {
  local pvc_names=()
  mapfile -t pvc_names < <(
    {
      kubectl -n "${namespace}" get pvc \
        -l "app.kubernetes.io/instance=${release}" \
        -o name 2>/dev/null || true
      kubectl -n "${namespace}" get pvc \
        -l "release=${release}" \
        -o name 2>/dev/null || true
    } | sort -u
  )

  if (( ${#pvc_names[@]} > 0 )); then
    kubectl -n "${namespace}" delete "${pvc_names[@]}" \
      --ignore-not-found \
      --timeout="${uninstall_timeout}"
  fi
}

delete_release_released_pvs() {
  local pv_names=()
  mapfile -t pv_names < <(
    kubectl get pv -o jsonpath='{range .items[?(@.status.phase=="Released")]}{.metadata.name}{"\t"}{.spec.claimRef.namespace}{"\t"}{.spec.claimRef.name}{"\n"}{end}' |
      awk -v namespace="${namespace}" -v release="${release}" '
        {
          data_prefix = "^data-" release "-"
          logs_prefix = "^logs-" release "-"
          redis_prefix = "^redis-db-" release "-"
          if ($2 == namespace && ($3 ~ release || $3 ~ data_prefix || $3 ~ logs_prefix || $3 ~ redis_prefix)) {
            print $1
          }
        }
      '
  )

  if (( ${#pv_names[@]} > 0 )); then
    kubectl delete pv "${pv_names[@]}" --ignore-not-found
  fi
}

wait_for_ready() {
  kubectl -n "${namespace}" rollout status "deployment/${release}-api-server" --timeout="${timeout}"
  kubectl -n "${namespace}" rollout status "deployment/${release}-scheduler" --timeout="${timeout}"
  kubectl -n "${namespace}" rollout status "deployment/${release}-dag-processor" --timeout="${timeout}"
  kubectl -n "${namespace}" rollout status "statefulset/${release}-worker" --timeout="${timeout}"
  kubectl -n "${namespace}" rollout status "statefulset/${release}-triggerer" --timeout="${timeout}"
  kubectl -n "${namespace}" rollout status "deployment/${release}-marquez" --timeout="${timeout}"
  kubectl -n "${namespace}" rollout status "deployment/${release}-marquez-web" --timeout="${timeout}"
  kubectl -n "${namespace}" wait \
    --for=condition=Ready "nebariapp/${release}-nebari-data-engineering-pack-airflow" \
    --timeout="${timeout}"
  kubectl -n "${namespace}" wait \
    --for=condition=Ready "nebariapp/${release}-nebari-data-engineering-pack-marquez" \
    --timeout="${timeout}"
  kubectl -n "${namespace}" wait \
    --for=condition=Ready "nebariapp/${release}-nebari-data-engineering-pack-marquez-api" \
    --timeout="${timeout}"
}

validate_browser_and_lineage() {
  local pass_name
  local expected_marquez_text
  pass_name="$1"
  expected_marquez_text="${EXPECT_MARQUEZ_TEXT:-nebari_pack_smoke}"

  NAMESPACE="${namespace}" \
  RELEASE_NAME="${release}" \
  ./scripts/emit-openlineage-smoke.sh

  if [[ "${validate_dag_lineage}" == "true" ]]; then
    NAMESPACE="${namespace}" \
    RELEASE_NAME="${release}" \
    OPENLINEAGE_NAMESPACE="${OPENLINEAGE_NAMESPACE:-data-platform}" \
    ./scripts/validate-airflow-dag-lineage.sh
    expected_marquez_text="${DAG_ID:-openlineage_smoke}"
  fi

  EXPECT_MARQUEZ_TEXT="${expected_marquez_text}" \
  EXPECT_LANDING_HEALTHY="${EXPECT_LANDING_HEALTHY:-true}" \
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

helm repo add apache-airflow https://airflow.apache.org >/dev/null 2>&1 || true
helm repo add bitnami https://charts.bitnami.com/bitnami >/dev/null 2>&1 || true
helm dependency build charts/marquez
helm dependency build .

uninstall_release
if [[ "${delete_pvcs}" == "true" ]]; then
  delete_release_released_pvs
  delete_release_pvcs
  delete_release_released_pvs
fi

helm upgrade --install "${release}" . \
  --namespace "${namespace}" \
  "${value_args[@]}" \
  "${base_set_args[@]}" \
  "${extra_args[@]}" \
  --wait \
  --timeout "${timeout}"

wait_for_ready
validate_browser_and_lineage "install"

helm upgrade "${release}" . \
  --namespace "${namespace}" \
  "${value_args[@]}" \
  "${base_set_args[@]}" \
  "${extra_args[@]}" \
  --set nebariapp.airflow.landingPage.priority=10 \
  --wait \
  --timeout "${timeout}"

wait_for_ready
validate_browser_and_lineage "upgrade"

if [[ "${keep_installed}" != "true" ]]; then
  uninstall_release
  if [[ "${delete_pvcs}" == "true" ]]; then
    delete_release_pvcs
    delete_release_released_pvs
  fi
fi

echo "E2E validation completed successfully. Artifacts: ${artifact_dir}"
