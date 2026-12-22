#!/usr/bin/env bash
set -euo pipefail

usage() {
  cat <<'EOF'
Prepare a disposable Nebari cluster for the Argo CD example.

Usage: NEBARI_BASE_DOMAIN=<domain> REPO_URL=<git-url> prepare-ci-argocd.sh <output>

Creates the labeled pack namespace and the Secrets from
examples/argocd/README.md, then writes examples/argocd/application.yaml to
<output> with REPO_URL, the base domain and values-nebari-ca.yaml for the
cluster's private CA. Set SKIP_CLUSTER=true to only write the Application.
EOF
}

if [[ "${1:-}" == "-h" || "${1:-}" == "--help" ]]; then
  usage
  exit 0
fi

output="${1:-}"
if [[ -z "${output}" || -z "${NEBARI_BASE_DOMAIN:-}" || -z "${REPO_URL:-}" ]]; then
  usage >&2
  exit 2
fi

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ns="${NAMESPACE:-data-engineering}"

if [[ "${SKIP_CLUSTER:-false}" != "true" ]]; then
  kubectl create namespace "$ns" --dry-run=client -o yaml | kubectl apply -f -
  kubectl label namespace "$ns" nebari.dev/managed=true --overwrite

  # Same commands as examples/argocd/README.md step 3.
  kubectl -n "$ns" create secret generic data-eng-marquez-postgresql \
    --from-literal=postgres-password="$(openssl rand -hex 24)" \
    --from-literal=password="$(openssl rand -hex 24)"
  redis_password="$(openssl rand -hex 16)"
  kubectl -n "$ns" create secret generic data-eng-airflow-fernet-key \
    --from-literal=fernet-key="$(openssl rand -base64 32 | tr '+/' '-_')"
  kubectl -n "$ns" create secret generic data-eng-airflow-api-secret-key \
    --from-literal=api-secret-key="$(openssl rand -hex 32)"
  kubectl -n "$ns" create secret generic data-eng-airflow-jwt-secret \
    --from-literal=jwt-secret="$(openssl rand -hex 32)"
  kubectl -n "$ns" create secret generic data-eng-airflow-redis \
    --from-literal=password="$redis_password"
  kubectl -n "$ns" create secret generic data-eng-airflow-broker-url \
    --from-literal=connection="redis://:${redis_password}@data-eng-redis:6379/0"
fi

# Install the example as documented. Only the repository, the domain and the
# CA profile differ: NIC's default CI cluster uses a self-signed CA.
yq '
  .spec.source.repoURL = strenv(REPO_URL) |
  (.spec.source.helm.valueFiles | to_entries | .[] | select(.value == "values-nebari.yaml") | .key) as $i |
  .spec.source.helm.valueFiles |= .[:$i + 1] + ["values-nebari-ca.yaml"] + .[$i + 1:] |
  .spec.source.helm.values |= (from_yaml | .global.nebari.baseDomain = strenv(NEBARI_BASE_DOMAIN) | to_yaml)
' "${repo_root}/examples/argocd/application.yaml" > "${output}"
