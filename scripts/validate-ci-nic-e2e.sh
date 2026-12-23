#!/usr/bin/env bash
set -euo pipefail

usage() {
  cat <<'EOF'
Validate an Argo CD install of the pack on a disposable NIC cluster.

Required:
  NEBARI_BASE_DOMAIN=<base-domain>

Useful overrides:
  NAMESPACE=data-engineering
  RELEASE_NAME=data-eng
  KEYCLOAK_USERNAME=ci-viewer
  KEYCLOAK_GROUP=/airflow-viewer
  EXPECTED_AIRFLOW_ROLE=Viewer
  KEYCLOAK_URL=https://keycloak.<base-domain>
  KEYCLOAK_REALM=nebari
  ARTIFACT_DIR=/tmp/nebari-pack-validation/ci
  SKIP_LANDING=true

Checks NebariApp conditions, creates a Keycloak test user in KEYCLOAK_GROUP
with a random password, emits a smoke lineage event, runs the sample DAG and
matches its lineage in Marquez, signs in to Airflow and Marquez with
Playwright (and Launchpad with SKIP_LANDING=false), and checks the Airflow
role that sign-in produced.
Keycloak and pack hostnames must resolve to the gateway. Needs Node.js with
`playwright` resolvable, `jq`, NIC's trust bundle ConfigMap and Keycloak
master admin Secret from NIC.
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
username="${KEYCLOAK_USERNAME:-ci-viewer}"
group="${KEYCLOAK_GROUP:-/airflow-viewer}"
expected_role="${EXPECTED_AIRFLOW_ROLE:-Viewer}"
artifact_dir="${ARTIFACT_DIR:-/tmp/nebari-pack-validation/ci}"
keycloak_url="${KEYCLOAK_URL:-https://keycloak.${base_domain}}"
keycloak_realm="${KEYCLOAK_REALM:-nebari}"
repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

for app in airflow marquez marquez-api; do
  for condition in Ready RoutingReady TLSReady AuthReady; do
    kubectl -n "${namespace}" wait "nebariapp/${release}-nebari-data-engineering-pack-${app}" \
      "--for=condition=${condition}" --timeout=5m
  done
done

admin_secret() {
  kubectl -n keycloak get secret keycloak-admin-credentials -o "jsonpath={.data.$1}" | base64 -d
}

# Same ConfigMap that values-nebari-ca.yaml mounts into Airflow API server.
ca_file="$(mktemp)"
trap 'rm -f "${ca_file}"' EXIT
kubectl -n "${namespace}" get configmap nebari-trust-bundle \
  -o jsonpath='{.data.ca-certificates\.crt}' > "${ca_file}"

password="$(openssl rand -hex 16)"
# The operator creates Airflow's Keycloak groups. Wait for the group, then
# create the user with it.
KEYCLOAK_URL="${keycloak_url%/}" KEYCLOAK_REALM="${keycloak_realm}" CA_FILE="${ca_file}" \
KEYCLOAK_ADMIN_USERNAME="$(admin_secret admin-username)" \
KEYCLOAK_ADMIN_PASSWORD="$(admin_secret admin-password)" \
TEST_USERNAME="${username}" TEST_PASSWORD="${password}" TEST_GROUP="${group}" \
python3 - <<'EOF'
import json
import os
import ssl
import time
import urllib.parse
import urllib.request

base = os.environ["KEYCLOAK_URL"]
ctx = ssl.create_default_context(cafile=os.environ["CA_FILE"])


def call(method, path, body=None, token=None, form=None):
    headers = {}
    data = None
    if form is not None:
        data = urllib.parse.urlencode(form).encode()
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    elif body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(base + path, data=data, method=method, headers=headers)
    with urllib.request.urlopen(request, context=ctx, timeout=30) as response:
        payload = response.read()
        return json.loads(payload) if payload else response.headers.get("Location")


token = call("POST", "/realms/master/protocol/openid-connect/token", form={
    "grant_type": "password",
    "client_id": "admin-cli",
    "username": os.environ["KEYCLOAK_ADMIN_USERNAME"],
    "password": os.environ["KEYCLOAK_ADMIN_PASSWORD"],
})["access_token"]
admin = f"/admin/realms/{os.environ['KEYCLOAK_REALM']}"
group_path = os.environ["TEST_GROUP"]
group_name = group_path.rstrip("/").rsplit("/", 1)[-1]
deadline = time.time() + 300
group_id = None
while group_id is None:
    query = urllib.parse.urlencode({"search": group_name, "exact": "true"})
    for group in call("GET", f"{admin}/groups?{query}", token=token):
        stack = [group]
        while stack:
            item = stack.pop()
            if item.get("path") == group_path:
                group_id = item["id"]
            stack.extend(item.get("subGroups") or [])
    if group_id is None:
        if time.time() > deadline:
            raise SystemExit(f"Keycloak group {group_path} was not created")
        time.sleep(10)

username = os.environ["TEST_USERNAME"]
location = call("POST", f"{admin}/users", token=token, body={
    "username": username,
    "email": f"{username}@example.com",
    "firstName": "CI",
    "lastName": "Viewer",
    "enabled": True,
    "emailVerified": True,
    "credentials": [{"type": "password", "value": os.environ["TEST_PASSWORD"], "temporary": False}],
})
user_id = location.rsplit("/", 1)[-1]
call("PUT", f"{admin}/users/{user_id}/groups/{group_id}", token=token)
print(f"Created Keycloak user {username} in {group_path}")
EOF

cd "${repo_root}"
NAMESPACE="${namespace}" RELEASE_NAME="${release}" ./scripts/emit-openlineage-smoke.sh
NAMESPACE="${namespace}" RELEASE_NAME="${release}" ./scripts/validate-airflow-dag-lineage.sh

# Launchpad is part of NIC, not the pack, and its service list was empty or
# partial for a signed-in user in some CI runs. Skip it by default.
KEYCLOAK_USERNAME="${username}" KEYCLOAK_PASSWORD="${password}" \
NEBARI_BASE_DOMAIN="${base_domain}" NAMESPACE="${namespace}" \
SKIP_LANDING="${SKIP_LANDING:-true}" ARTIFACT_DIR="${artifact_dir}" \
EXPECT_MARQUEZ_AUTH_URL="${keycloak_url%/}/realms/${keycloak_realm}/protocol/openid-connect/auth" \
./scripts/validate-nebari-browser.cjs

# Airflow creates the user only after a completed Keycloak sign-in, with the
# roles mapped from its groups.
roles="$(kubectl -n "${namespace}" exec "deploy/${release}-api-server" -c api-server -- \
  airflow users list -o json 2>/dev/null |
  jq -r --arg user "${username}" '.[] | select(.username == $user) | .roles | join(" ")')"
if [[ "${roles}" != "${expected_role}" ]]; then
  echo "Airflow user ${username} has roles '${roles}', expected '${expected_role}'" >&2
  exit 1
fi
echo "Airflow user ${username} signed in through Keycloak with role ${roles}"
