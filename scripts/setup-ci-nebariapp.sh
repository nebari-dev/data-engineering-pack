#!/usr/bin/env bash
# Bootstrap the operator's dependencies in an ephemeral kind cluster.
set -euo pipefail

: "${OPERATOR_REF:?Set OPERATOR_REF to the operator release}"
operator_dir="${OPERATOR_DIR:-.worktrees/nebari-operator}"

kubectl apply -f https://raw.githubusercontent.com/metallb/metallb/v0.14.8/config/manifests/metallb-native.yaml
kubectl wait -n metallb-system --for=condition=available deployment/controller --timeout=120s
kubectl rollout status -n metallb-system daemonset/speaker --timeout=120s
python - <<'PY'
import ipaddress
import json
import subprocess

network = json.loads(subprocess.check_output(['docker', 'network', 'inspect', 'kind']))[0]
subnet = next(ipaddress.ip_network(item['Subnet']) for item in network['IPAM']['Config']
              if ipaddress.ip_network(item['Subnet']).version == 4)
pool = {'apiVersion': 'metallb.io/v1beta1', 'kind': 'IPAddressPool',
        'metadata': {'name': 'kind-pool', 'namespace': 'metallb-system'},
        'spec': {'addresses': [f'{subnet[-56]}-{subnet[-6]}']}}
advertisement = {'apiVersion': 'metallb.io/v1beta1', 'kind': 'L2Advertisement',
                 'metadata': {'name': 'kind-l2', 'namespace': 'metallb-system'},
                 'spec': {'ipAddressPools': ['kind-pool']}}
subprocess.run(['kubectl', 'apply', '-f', '-'], check=True, text=True,
               input=json.dumps({'apiVersion': 'v1', 'kind': 'List', 'items': [pool, advertisement]}))
PY

"${operator_dir}/dev/scripts/services/install.sh"
"${operator_dir}/dev/scripts/services/keycloak/setup.sh"
kubectl apply -f "https://github.com/nebari-dev/nebari-operator/releases/download/${OPERATOR_REF}/install.yaml"
kubectl wait --for=condition=Established crd/nebariapps.reconcilers.nebari.dev --timeout=120s
# The release manifest leaves per-app TLS disabled. Use the development CA
# so TLSReady is exercised, including hostnames outside the shared wildcard.
kubectl set env -n nebari-operator-system deployment/nebari-operator-controller-manager \
  TLS_CLUSTER_ISSUER_NAME=nebari-ca-issuer
kubectl rollout status -n nebari-operator-system deployment/nebari-operator-controller-manager --timeout=120s
