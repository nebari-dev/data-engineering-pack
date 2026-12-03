"""Check Marquez for completed lineage from one Airflow DAG run."""

import json
import sys
import urllib.error
import urllib.parse
import urllib.request


def has_completed_run(marquez_service, namespace, dag_id, run_id):
    namespace_path = urllib.parse.quote(namespace, safe="")
    dag_path = urllib.parse.quote(dag_id, safe="")
    url = (
        f"http://{marquez_service}:80/api/v1/namespaces/"
        f"{namespace_path}/jobs/{dag_path}/runs?limit=100"
    )
    try:
        with urllib.request.urlopen(url, timeout=30) as response:
            runs = json.load(response)["runs"]
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return False
        raise

    for run in runs:
        facet = (run.get("facets") or {}).get("airflowDagRun") or {}
        dag_run = facet.get("dagRun") or {}
        if (
            dag_run.get("dag_id") == dag_id
            and dag_run.get("run_id") == run_id
            and run.get("state") == "COMPLETED"
        ):
            return True
    return False


if __name__ == "__main__":
    service, namespace, dag_id, run_id = sys.argv[1:]
    if not has_completed_run(service, namespace, dag_id, run_id):
        raise SystemExit(f"Completed Marquez lineage pending for DAG {dag_id} run {run_id}")
    print(json.dumps({"status": "ok", "namespace": namespace, "dagId": dag_id, "runId": run_id}))
