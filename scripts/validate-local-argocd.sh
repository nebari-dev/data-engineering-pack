#!/usr/bin/env bash
set -euo pipefail

usage() {
  cat <<'EOF'
Validate a local ArgoCD sync of this chart.

Required:
  NEBARI_BASE_DOMAIN=<base-domain>

Useful overrides:
  ARGOCD_NAMESPACE=argocd
  ARGOCD_PROJECT=nebari-apps
  ARGOCD_APP_NAME=nebari-data-engineering-pack-local
  NAMESPACE=data-engineering-argocd
  RELEASE_NAME=data-eng-argocd
  REPO_URL=<git-url>
  TARGET_REVISION=<local-git-ref-or-sha>
  GATEWAY_NAMESPACE=envoy-gateway-system
  NEBARI_SYSTEM_NAMESPACE=nebari-system
  KEYCLOAK_USERNAME=<test-user>
  KEYCLOAK_PASSWORD=<test-password>
  AIRFLOW_FERNET_KEY=<local-fernet-key>
  AIRFLOW_API_SECRET_KEY=<local-api-secret>
  AIRFLOW_JWT_SECRET=<local-jwt-secret>
  AIRFLOW_REDIS_PASSWORD=<local-redis-password>
  KEEP_ARGOCD_APP=true
  EXPECT_LANDING_HEALTHY=false
  ARTIFACT_DIR=/tmp/nebari-pack-validation/argocd

Resolve TARGET_REVISION locally, defaulting to HEAD. Commit must exist in REPO_URL.
Create ArgoCD Application, request full hook synchronization, wait for completed
operation and healthy revision, run browser/OpenLineage validation, then delete
Application unless KEEP_ARGOCD_APP=true.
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

argocd_namespace="${ARGOCD_NAMESPACE:-argocd}"
argocd_project="${ARGOCD_PROJECT:-nebari-apps}"
app_name="${ARGOCD_APP_NAME:-nebari-data-engineering-pack-local}"
namespace="${NAMESPACE:-data-engineering-argocd}"
release="${RELEASE_NAME:-data-eng-argocd}"
repo_url="${REPO_URL:-$(git config --get remote.origin.url)}"
target_revision="$(git rev-parse --verify "${TARGET_REVISION:-HEAD}^{commit}")"
timeout_seconds="${TIMEOUT_SECONDS:-900}"
keep_argocd_app="${KEEP_ARGOCD_APP:-false}"
artifact_dir="${ARTIFACT_DIR:-/tmp/nebari-pack-validation/argocd}"
airflow_hostname="${AIRFLOW_HOSTNAME:-airflow-argocd.${base_domain}}"
marquez_hostname="${MARQUEZ_HOSTNAME:-lineage-argocd.${base_domain}}"
marquez_api_hostname="${MARQUEZ_API_HOSTNAME:-api.lineage-argocd.${base_domain}}"
airflow_username="${AIRFLOW_USERNAME:-admin}"
airflow_password="${AIRFLOW_PASSWORD:-admin}"
marquez_password="${MARQUEZ_POSTGRES_PASSWORD:-test-postgres-password}"
airflow_fernet_key="${AIRFLOW_FERNET_KEY:-MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY=}"
airflow_api_secret_key="${AIRFLOW_API_SECRET_KEY:-local-api-secret-key}"
airflow_jwt_secret="${AIRFLOW_JWT_SECRET:-local-jwt-secret}"
airflow_redis_password="${AIRFLOW_REDIS_PASSWORD:-local-redis-password}"
gateway_namespace="${GATEWAY_NAMESPACE:-envoy-gateway-system}"
nebari_system_namespace="${NEBARI_SYSTEM_NAMESPACE:-nebari-system}"

require_command() {
  command -v "$1" >/dev/null || {
    echo "Missing required command: $1" >&2
    exit 2
  }
}

request_sync() {
  local deadline snapshot version operation phase patch_error
  deadline=$((SECONDS + timeout_seconds))
  sync_token="$(node -p 'require("crypto").randomUUID()')"

  while (( SECONDS < deadline )); do
    snapshot="$(kubectl -n "${argocd_namespace}" get application "${app_name}" \
      -o jsonpath='{.metadata.resourceVersion}{"|"}{.operation}{"|"}{.status.operationState.phase}')"
    IFS='|' read -r version operation phase <<< "${snapshot}"
    if [[ -n "${operation}" || "${phase}" == Running || "${phase}" == Terminating ]]; then
      sleep 2
      continue
    fi
    # Match Argo operation requests: clear previous results and guard concurrent changes.
    if patch_error="$(kubectl -n "${argocd_namespace}" patch application "${app_name}" \
      --type merge -p "{\"metadata\":{\"resourceVersion\":\"${version}\"},\"status\":{\"operationState\":null},\"operation\":{\"initiatedBy\":{\"username\":\"${sync_token}\"},\"sync\":{\"revision\":\"${target_revision}\",\"prune\":true,\"syncStrategy\":{\"hook\":{}},\"syncOptions\":[\"ServerSideApply=true\"]}}}" 2>&1)"; then
      return
    fi
    if [[ "${patch_error}" != *Conflict* && "${patch_error}" != *"object has been modified"* ]]; then
      echo "${patch_error}" >&2
      exit 1
    fi
    sleep 2
  done
  echo "Timed out requesting Argo synchronization for ${app_name}" >&2
  exit 1
}

wait_for_app() {
  local deadline status token phase synced health revision result_revision operation
  deadline=$((SECONDS + timeout_seconds))

  until false; do
    status="$(kubectl -n "${argocd_namespace}" get application "${app_name}" \
      -o jsonpath='{.status.operationState.operation.initiatedBy.username}{"|"}{.status.operationState.phase}{"|"}{.status.sync.status}{"|"}{.status.health.status}{"|"}{.status.sync.revision}{"|"}{.status.operationState.syncResult.revision}{"|"}{.operation}' 2>/dev/null || true)"
    IFS='|' read -r token phase synced health revision result_revision operation <<< "${status}"
    if [[ "${token}" == "${sync_token}" ]]; then
      if [[ "${phase}" == Failed || "${phase}" == Error ]]; then
        echo "Argo synchronization ${phase} for ${app_name} at ${target_revision}" >&2
        kubectl -n "${argocd_namespace}" get application "${app_name}" \
          -o jsonpath='{.status.operationState.message}{"\n"}' >&2 || true
        exit 1
      fi
      if [[ "${phase}" == Succeeded && "${synced}" == Synced && "${health}" == Healthy \
        && "${revision}" == "${target_revision}" && "${result_revision}" == "${target_revision}" \
        && -z "${operation}" ]]; then
        return
      fi
    fi
    if (( SECONDS >= deadline )); then
      echo "Timed out waiting for ArgoCD Application ${app_name}; last status: ${status:-unknown}" >&2
      kubectl -n "${argocd_namespace}" get application "${app_name}" -o yaml || true
      exit 1
    fi
    sleep 10
  done
}

wait_for_nebariapp() {
  local app_name="$1"
  local condition

  for condition in Ready TLSReady RoutingReady AuthReady; do
    if ! kubectl -n "${namespace}" wait \
      "--for=condition=${condition}" "nebariapp/${app_name}" \
      --timeout=5m; then
      echo "Timed out waiting for NebariApp ${app_name} condition ${condition}" >&2
      kubectl -n "${namespace}" get "nebariapp/${app_name}" -o yaml || true
      exit 1
    fi
  done
}

wait_for_https_endpoint() {
  local name="$1"
  local url="$2"
  local deadline status
  deadline=$((SECONDS + timeout_seconds))
  status="unknown"

  until false; do
    status="$(curl -k -sS --connect-timeout 5 --max-time 10 \
      -o /dev/null -w '%{http_code}' "${url}" 2>/dev/null || echo 000)"

    # Nebari-protected routes normally return 302 to Keycloak before login.
    # Treat other non-404 client responses as routable; browser validation
    # performs the authenticated UI checks immediately after this gate.
    if [[ "${status}" =~ ^[0-9]{3}$ ]] && (( status >= 200 && status < 500 && status != 404 )); then
      return
    fi

    if (( SECONDS >= deadline )); then
      echo "Timed out waiting for ${name} endpoint ${url}; last HTTP status: ${status}" >&2
      kubectl -n "${namespace}" get httproute,nebariapp -o wide || true
      exit 1
    fi

    sleep 10
  done
}

cleanup() {
  if [[ "${keep_argocd_app}" == "true" ]]; then
    return
  fi
  kubectl -n "${argocd_namespace}" delete application "${app_name}" --ignore-not-found --timeout=5m
  kubectl -n "${namespace}" delete secret \
    "${release}-airflow-fernet-key" \
    "${release}-airflow-api-secret-key" \
    "${release}-airflow-jwt-secret" \
    "${release}-airflow-redis" \
    "${release}-airflow-broker-url" \
    --ignore-not-found || true
  kubectl delete namespace "${namespace}" --ignore-not-found --timeout=5m || true
}

create_test_secret() {
  local secret_name="$1"
  local key="$2"
  local value="$3"

  kubectl -n "${namespace}" create secret generic "${secret_name}" \
    "--from-literal=${key}=${value}" \
    --dry-run=client \
    -o yaml | kubectl apply -f -
}

require_command git
require_command kubectl
require_command node
require_command curl

trap cleanup EXIT

kubectl create namespace "${argocd_namespace}" --dry-run=client -o yaml | kubectl apply -f -

cat <<EOF | kubectl apply -f -
apiVersion: v1
kind: Namespace
metadata:
  name: ${namespace}
  labels:
    nebari.dev/managed: "true"
EOF

create_test_secret "${release}-airflow-fernet-key" fernet-key "${airflow_fernet_key}"
create_test_secret "${release}-airflow-api-secret-key" api-secret-key "${airflow_api_secret_key}"
create_test_secret "${release}-airflow-jwt-secret" jwt-secret "${airflow_jwt_secret}"
create_test_secret "${release}-airflow-redis" password "${airflow_redis_password}"
create_test_secret "${release}-airflow-broker-url" connection "redis://:${airflow_redis_password}@${release}-redis:6379/0"

cat <<EOF | kubectl apply -f -
apiVersion: argoproj.io/v1alpha1
kind: Application
metadata:
  name: ${app_name}
  namespace: ${argocd_namespace}
  finalizers:
    - resources-finalizer.argocd.argoproj.io
spec:
  project: ${argocd_project}
  destination:
    server: https://kubernetes.default.svc
    namespace: ${namespace}
  ignoreDifferences:
    - group: apps
      kind: StatefulSet
      jqPathExpressions:
        - .spec.volumeClaimTemplates[]?.apiVersion
        - .spec.volumeClaimTemplates[]?.kind
        - .spec.volumeClaimTemplates[]?.status
  source:
    repoURL: ${repo_url}
    targetRevision: ${target_revision}
    path: .
    helm:
      releaseName: ${release}
      valueFiles:
        - values-nebari.yaml
        - values-argocd.yaml
      parameters:
        - name: global.nebari.baseDomain
          value: ${base_domain}
        - name: nebariapp.airflow.hostname
          value: ${airflow_hostname}
        - name: nebariapp.marquez.hostname
          value: ${marquez_hostname}
        - name: nebariapp.marquezApi.hostname
          value: ${marquez_api_hostname}
        - name: marquez.postgresql.auth.password
          value: ${marquez_password}
        - name: airflow.fernetKeySecretName
          value: ${release}-airflow-fernet-key
        - name: airflow.apiSecretKeySecretName
          value: ${release}-airflow-api-secret-key
        - name: airflow.jwtSecretName
          value: ${release}-airflow-jwt-secret
        - name: airflow.redis.passwordSecretName
          value: ${release}-airflow-redis
        - name: airflow.data.brokerUrlSecretName
          value: ${release}-airflow-broker-url
        - name: airflow.createUserJob.enabled
          value: "true"
        - name: airflow.createUserJob.defaultUser.role
          value: Admin
        - name: airflow.createUserJob.defaultUser.username
          value: ${airflow_username}
        - name: airflow.createUserJob.defaultUser.email
          value: admin@example.com
        - name: airflow.createUserJob.defaultUser.firstName
          value: admin
        - name: airflow.createUserJob.defaultUser.lastName
          value: user
        - name: airflow.createUserJob.defaultUser.password
          value: ${airflow_password}
        - name: networkPolicy.enabled
          value: "true"
        - name: networkPolicy.allowSameNamespace
          value: "false"
        - name: networkPolicy.allowedNamespaces[0]
          value: ${gateway_namespace}
        - name: networkPolicy.allowedNamespaces[1]
          value: ${nebari_system_namespace}
  syncPolicy:
    automated: null
    managedNamespaceMetadata:
      labels:
        nebari.dev/managed: "true"
    syncOptions:
      - CreateNamespace=true
      - ServerSideApply=true
EOF

request_sync
wait_for_app

wait_for_nebariapp "${release}-nebari-data-engineering-pack-airflow"
wait_for_nebariapp "${release}-nebari-data-engineering-pack-marquez"
wait_for_nebariapp "${release}-nebari-data-engineering-pack-marquez-api"
wait_for_https_endpoint Airflow "https://${airflow_hostname}/"
wait_for_https_endpoint Marquez "https://${marquez_hostname}/"
wait_for_https_endpoint "Marquez API" "https://${marquez_api_hostname}/api/v1/namespaces"

NAMESPACE="${namespace}" RELEASE_NAME="${release}" ./scripts/emit-openlineage-smoke.sh

EXPECT_MARQUEZ_TEXT=nebari_pack_smoke \
EXPECT_LANDING_HEALTHY="${EXPECT_LANDING_HEALTHY:-true}" \
NEBARI_BASE_URL="https://${base_domain}/" \
AIRFLOW_URL="https://${airflow_hostname}/" \
MARQUEZ_URL="https://${marquez_hostname}/" \
KEYCLOAK_USERNAME="${KEYCLOAK_USERNAME:-}" \
KEYCLOAK_PASSWORD="${KEYCLOAK_PASSWORD:-}" \
AIRFLOW_USERNAME="${airflow_username}" \
AIRFLOW_PASSWORD="${airflow_password}" \
ARTIFACT_DIR="${artifact_dir}" \
./scripts/validate-nebari-browser.cjs

echo "ArgoCD validation completed successfully. Artifacts: ${artifact_dir}"
