#!/usr/bin/env bash
set -euo pipefail

usage() {
  cat <<'EOF'
Prepare a disposable Nebari cluster for the Argo CD example.

Usage: NEBARI_BASE_DOMAIN=<domain> REPO_URL=<git-url> prepare-ci-argocd.sh <output>

Creates namespace and Secrets for Argo CD example, then writes Application
to <output> with REPO_URL, NEBARI_BASE_DOMAIN and values-nebari-ca.yaml.
Set NAMESPACE to override destination namespace (default data-engineering).
Set SKIP_CLUSTER=true to write only Application.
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

  bash "${repo_root}/examples/argocd/create-secrets.sh" "$ns"
fi

NAMESPACE="$ns" yq '
  .spec.destination.namespace = strenv(NAMESPACE) |
  .spec.source.repoURL = strenv(REPO_URL) |
  (.spec.source.helm.valueFiles | to_entries | .[] | select(.value == "values-nebari.yaml") | .key) as $i |
  .spec.source.helm.valueFiles |= .[:$i + 1] + ["values-nebari-ca.yaml"] + .[$i + 1:] |
  .spec.source.helm.values |= (from_yaml | .global.nebari.baseDomain = strenv(NEBARI_BASE_DOMAIN) | to_yaml)
' "${repo_root}/examples/argocd/application.yaml" > "${output}"
