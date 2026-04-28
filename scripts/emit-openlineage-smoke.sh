#!/usr/bin/env bash
set -euo pipefail

namespace="${NAMESPACE:-data-engineering}"
release="${RELEASE_NAME:-data-eng}"
marquez_service="${MARQUEZ_SERVICE:-${release}-nebari-data-engineering-pack-marquez}"
job_namespace="${OPENLINEAGE_NAMESPACE:-nebari-pack-smoke}"
job_name="${OPENLINEAGE_JOB_NAME:-nebari_pack_smoke}"
output_name="${OPENLINEAGE_OUTPUT_NAME:-nebari_pack_smoke_output}"
run_id="${OPENLINEAGE_RUN_ID:-$(cat /proc/sys/kernel/random/uuid)}"
event_time="${OPENLINEAGE_EVENT_TIME:-$(date -u +%Y-%m-%dT%H:%M:%SZ)}"

kubectl -n "${namespace}" exec -i "deploy/${release}-api-server" -c api-server -- \
  python - "${run_id}" "${event_time}" "${job_namespace}" "${job_name}" "${output_name}" "${marquez_service}" <<'PY'
import json
import sys
import urllib.parse
import urllib.request

run_id, event_time, namespace, job_name, output_name, marquez_service = sys.argv[1:]
base = f"http://{marquez_service}:80"
event = {
    "eventType": "COMPLETE",
    "eventTime": event_time,
    "run": {"runId": run_id},
    "job": {"namespace": namespace, "name": job_name},
    "producer": "https://github.com/nebari-dev/nebari-data-engineering-pack",
    "schemaURL": "https://openlineage.io/spec/1-0-5/OpenLineage.json#/definitions/RunEvent",
    "inputs": [],
    "outputs": [{"namespace": namespace, "name": output_name}],
}

req = urllib.request.Request(
    f"{base}/api/v1/lineage",
    data=json.dumps(event).encode(),
    headers={"Content-Type": "application/json"},
    method="POST",
)
with urllib.request.urlopen(req, timeout=30) as resp:
    if resp.status not in (200, 201, 202):
        raise SystemExit(f"unexpected lineage POST status {resp.status}")

ns_path = urllib.parse.quote(namespace, safe="")
job_path = urllib.parse.quote(job_name, safe="")
with urllib.request.urlopen(f"{base}/api/v1/namespaces/{ns_path}/jobs/{job_path}", timeout=30) as resp:
    body = json.loads(resp.read().decode())
    if resp.status != 200:
        raise SystemExit(f"unexpected Marquez job status {resp.status}")

print(json.dumps({
    "status": "ok",
    "namespace": namespace,
    "jobName": job_name,
    "runId": run_id,
    "marquezJob": body.get("id", {}),
}, sort_keys=True))
PY
