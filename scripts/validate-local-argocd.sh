#!/usr/bin/env bash
set -euo pipefail

usage() {
  cat <<'EOF'
Validate a local ArgoCD sync of this chart.

Required:
  NEBARI_BASE_DOMAIN=<base-domain>

Useful overrides:
  ARGOCD_NAMESPACE=argocd
  ARGOCD_APP_NAME=nebari-data-engineering-pack-local
  NAMESPACE=data-engineering-argocd
  RELEASE_NAME=data-eng-argocd
  REPO_URL=<git-url>
  TARGET_REVISION=<branch-or-sha>
  GATEWAY_NAMESPACE=envoy-gateway-system
  NEBARI_SYSTEM_NAMESPACE=nebari-system
  AIRFLOW_FERNET_KEY=<local-fernet-key>
  AIRFLOW_API_SECRET_KEY=<local-api-secret>
  AIRFLOW_JWT_SECRET=<local-jwt-secret>
  AIRFLOW_REDIS_PASSWORD=<local-redis-password>
  KEEP_ARGOCD_APP=true
  EXPECT_LANDING_HEALTHY=false
  ARTIFACT_DIR=/tmp/nebari-pack-validation/argocd

The script creates an ArgoCD Application against the current repo/branch,
waits for Synced + Healthy, runs the browser/OpenLineage smoke validation, and
deletes the Application unless KEEP_ARGOCD_APP=true.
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
app_name="${ARGOCD_APP_NAME:-nebari-data-engineering-pack-local}"
namespace="${NAMESPACE:-data-engineering-argocd}"
release="${RELEASE_NAME:-data-eng-argocd}"
repo_url="${REPO_URL:-$(git config --get remote.origin.url)}"
target_revision="${TARGET_REVISION:-$(git rev-parse --abbrev-ref HEAD)}"
timeout_seconds="${TIMEOUT_SECONDS:-900}"
keep_argocd_app="${KEEP_ARGOCD_APP:-false}"
artifact_dir="${ARTIFACT_DIR:-/tmp/nebari-pack-validation/argocd}"
airflow_hostname="${AIRFLOW_HOSTNAME:-airflow-argocd.${base_domain}}"
marquez_hostname="${MARQUEZ_HOSTNAME:-lineage-argocd.${base_domain}}"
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

wait_for_app() {
  local deadline status
  deadline=$((SECONDS + timeout_seconds))

  until false; do
    status="$(kubectl -n "${argocd_namespace}" get application "${app_name}" \
      -o jsonpath='{.status.sync.status} {.status.health.status}' 2>/dev/null || true)"
    if [[ "${status}" == "Synced Healthy" ]]; then
      return
    fi
    if (( SECONDS >= deadline )); then
      echo "Timed out waiting for ArgoCD Application ${app_name}; last status: ${status:-unknown}" >&2
      kubectl -n "${argocd_namespace}" get application "${app_name}" -o yaml || true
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
  kubectl delete namespace "${namespace}" --ignore-not-found --timeout=5m || true
}

require_command git
require_command kubectl
require_command node

trap cleanup EXIT

kubectl create namespace "${argocd_namespace}" --dry-run=client -o yaml | kubectl apply -f -

cat <<EOF | kubectl apply -f -
apiVersion: argoproj.io/v1alpha1
kind: Application
metadata:
  name: ${app_name}
  namespace: ${argocd_namespace}
  finalizers:
    - resources-finalizer.argocd.argoproj.io
spec:
  project: default
  destination:
    server: https://kubernetes.default.svc
    namespace: ${namespace}
  source:
    repoURL: ${repo_url}
    targetRevision: ${target_revision}
    path: .
    helm:
      releaseName: ${release}
      valueFiles:
        - values-nebari.yaml
      parameters:
        - name: global.nebari.baseDomain
          value: ${base_domain}
        - name: nebariapp.airflow.hostname
          value: ${airflow_hostname}
        - name: nebariapp.marquez.hostname
          value: ${marquez_hostname}
        - name: marquez.postgresql.auth.password
          value: ${marquez_password}
        - name: airflow.fernetKey
          value: ${airflow_fernet_key}
        - name: airflow.apiSecretKey
          value: ${airflow_api_secret_key}
        - name: airflow.jwtSecret
          value: ${airflow_jwt_secret}
        - name: airflow.redis.password
          value: ${airflow_redis_password}
        - name: airflow.data.brokerUrl
          value: redis://:${airflow_redis_password}@${release}-redis:6379/0
        - name: airflow.webserver.defaultUser.enabled
          value: "true"
        - name: airflow.webserver.defaultUser.role
          value: Admin
        - name: airflow.webserver.defaultUser.username
          value: ${airflow_username}
        - name: airflow.webserver.defaultUser.email
          value: admin@example.com
        - name: airflow.webserver.defaultUser.firstName
          value: admin
        - name: airflow.webserver.defaultUser.lastName
          value: user
        - name: airflow.webserver.defaultUser.password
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
    automated:
      prune: true
      selfHeal: true
    managedNamespaceMetadata:
      labels:
        nebari.dev/managed: "true"
    syncOptions:
      - CreateNamespace=true
      - ServerSideApply=true
EOF

wait_for_app

kubectl -n "${namespace}" wait \
  --for=condition=Ready "nebariapp/${release}-nebari-data-engineering-pack-airflow" \
  --timeout=5m
kubectl -n "${namespace}" wait \
  --for=condition=Ready "nebariapp/${release}-nebari-data-engineering-pack-marquez" \
  --timeout=5m

NAMESPACE="${namespace}" RELEASE_NAME="${release}" ./scripts/emit-openlineage-smoke.sh

EXPECT_MARQUEZ_TEXT=nebari_pack_smoke \
EXPECT_LANDING_HEALTHY="${EXPECT_LANDING_HEALTHY:-true}" \
NEBARI_BASE_URL="https://${base_domain}/" \
AIRFLOW_URL="https://${airflow_hostname}/" \
MARQUEZ_URL="https://${marquez_hostname}/" \
AIRFLOW_USERNAME="${airflow_username}" \
AIRFLOW_PASSWORD="${airflow_password}" \
ARTIFACT_DIR="${artifact_dir}" \
./scripts/validate-nebari-browser.cjs

echo "ArgoCD validation completed successfully. Artifacts: ${artifact_dir}"
