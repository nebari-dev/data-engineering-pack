#!/usr/bin/env python3
"""Import the example DAGs and validate ArgoCD manifests and Helm inputs."""

import subprocess
import tempfile
import urllib.request
from pathlib import Path

import jsonschema
import yaml
from airflow.dag_processing.dagbag import DagBag

ROOT = Path(__file__).resolve().parents[1]
APPLICATION_CRD = (
    "https://raw.githubusercontent.com/argoproj/argo-cd/v3.0.6/"
    "manifests/crds/application-crd.yaml"
)


def main():
    dag_dir = ROOT / "examples/airflow-dags"
    dag_files = list(dag_dir.rglob("*.py"))
    if not dag_files:
        raise AssertionError("No example DAG files found")
    bag = DagBag(dag_folder=str(dag_dir), include_examples=False, safe_mode=False)
    if bag.import_errors:
        raise AssertionError(f"Example DAG import errors: {bag.import_errors}")
    loaded_files = {Path(dag.fileloc).resolve() for dag in bag.dags.values()}
    for path in dag_files:
        if path.resolve() not in loaded_files:
            raise AssertionError(f"No DAG loaded from {path.relative_to(ROOT)}")
    for dag in bag.dags.values():
        if not dag.tasks:
            raise AssertionError(f"Example DAG {dag.dag_id} has no tasks")
        dag.validate()

    with urllib.request.urlopen(APPLICATION_CRD, timeout=30) as response:
        crd = yaml.safe_load(response)
    schema = next(
        version["schema"]["openAPIV3Schema"]
        for version in crd["spec"]["versions"]
        if version["name"] == "v1alpha1"
    )
    manifests = sorted((ROOT / "examples/argocd").rglob("*.yaml"))
    if not manifests:
        raise AssertionError("No ArgoCD example manifests found")
    for path in manifests:
        for app in yaml.safe_load_all(path.read_text()):
            jsonschema.validate(app, schema)
            if app["apiVersion"] != "argoproj.io/v1alpha1" or app["kind"] != "Application":
                raise AssertionError(f"Expected an ArgoCD Application in {path}")
            source = app["spec"]["source"]
            chart = ROOT
            chart_metadata = yaml.safe_load((chart / "Chart.yaml").read_text())
            if source["chart"] != chart_metadata["name"]:
                raise AssertionError(f"Example {path} must deploy this pack's chart")
            if source["targetRevision"] != chart_metadata["version"]:
                raise AssertionError(f"Update the chart revision in {path} to match Chart.yaml")
            if source["repoURL"] != "https://nebari-dev.github.io/data-engineering-pack":
                raise AssertionError(f"Example {path} must use the pack's Helm repository")
            # Render this checkout with the example's inputs so PR changes are
            # validated before publishing the matching chart release.
            helm = source["helm"]
            args = ["helm", "template", helm["releaseName"], str(chart),
                    "--namespace", app["spec"]["destination"]["namespace"]]
            for values_file in helm.get("valueFiles", []):
                args.extend(["-f", str(chart / values_file)])
            with tempfile.TemporaryDirectory(prefix="pack-example-") as tmp:
                inline = Path(tmp) / "values.yaml"
                inline.write_text(helm.get("values", ""))
                args.extend(["-f", str(inline)])
                for parameter in helm.get("parameters", []):
                    flag = "--set-string" if parameter.get("forceString") else "--set"
                    args.extend([flag, f"{parameter['name']}={parameter['value']}"])
                rendered = Path(tmp) / "rendered.yaml"
                with rendered.open("w") as output:
                    subprocess.run(args, cwd=ROOT, stdout=output, check=True)
                subprocess.run(["kubeconform", "-strict", "-ignore-missing-schemas",
                                str(rendered)], check=True)
            print(f"Validated {path.relative_to(ROOT)}", flush=True)


if __name__ == "__main__":
    main()
