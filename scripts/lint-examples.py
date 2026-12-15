#!/usr/bin/env python3
"""Import the example DAGs and validate ArgoCD manifests and Helm inputs."""

import argparse
import importlib.metadata
import subprocess
import tempfile
import urllib.request
import warnings
from pathlib import Path

import jsonschema
import yaml
from airflow.dag_processing.dagbag import BundleDagBag

ROOT = Path(__file__).resolve().parents[1]
APPLICATION_CRD = (
    "https://raw.githubusercontent.com/argoproj/argo-cd/v3.0.6/"
    "manifests/crds/application-crd.yaml"
)


def validate_airflow_versions():
    defaults = yaml.safe_load((ROOT / "values.yaml").read_text())["airflow"]
    tag = defaults["defaultAirflowTag"]
    version = defaults["airflowVersion"]
    if tag.split("-python")[0] != version:
        raise AssertionError("airflow.airflowVersion must match image release version")
    expected = {"defaultAirflowTag": tag, "airflowVersion": version, "images.airflow.tag": tag}
    for path in sorted(ROOT.glob("values*.yaml")):
        airflow = yaml.safe_load(path.read_text()).get("airflow", {})
        pins = {key: airflow[key] for key in ("defaultAirflowTag", "airflowVersion") if key in airflow}
        image = airflow.get("images", {}).get("airflow", {})
        if "tag" in image:
            pins["images.airflow.tag"] = image["tag"]
        for key, value in pins.items():
            if value != expected[key]:
                raise AssertionError(f"{path.name}: airflow.{key}={value!r} differs from values.yaml ({expected[key]})")
    installed = importlib.metadata.version("apache-airflow")
    if installed != version:
        raise AssertionError(f"Example lint uses Airflow {installed}; values.yaml requires {version}")


def validate_integration_values():
    metadata = yaml.safe_load((ROOT / "nebari-integration.yaml").read_text())
    password = next(item for item in metadata["required_values"]
                    if item["path"] == "marquez.postgresql.auth.password")
    expected = {"marquez.enabled": True, "marquez.postgresql.enabled": True,
                "marquez.postgresql.auth.existingSecret": ""}
    if password.get("required_when") != expected:
        raise AssertionError("nebari-integration.yaml must make the database password conditional on existingSecret")
    if not any(item["path"] == "marquez.postgresql.auth.existingSecret"
               for item in metadata.get("optional_values", [])):
        raise AssertionError("nebari-integration.yaml must document the existingSecret alternative")
    for name in ("values.yaml", "values-nebari.yaml"):
        auth = yaml.safe_load((ROOT / name).read_text())["marquez"]["postgresql"]["auth"]
        if auth.get("existingSecret") != "":
            raise AssertionError(f"{name} must expose an empty existingSecret default")


def rendered_secrets(manifests):
    return {
        doc["metadata"]["name"]: (doc.get("data"), doc.get("stringData"))
        for doc in yaml.safe_load_all(manifests)
        if isinstance(doc, dict) and doc.get("kind") == "Secret"
    }


def validate_dags(dag_dir):
    dag_files = list(dag_dir.rglob("*.py"))
    if not dag_files:
        raise AssertionError(f"No example DAG files found in {dag_dir}")
    with warnings.catch_warnings():
        # Airflow also emits deprecated operator aliases as UserWarning.
        warnings.filterwarnings("error", message=".*deprecated.*", category=UserWarning)
        bag = BundleDagBag(dag_folder=dag_dir, bundle_path=dag_dir, safe_mode=False)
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


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--skip-chart-dependencies", action="store_true")
    args = parser.parse_args()

    validate_airflow_versions()
    validate_integration_values()
    if not args.skip_chart_dependencies:
        subprocess.run(["bash", str(ROOT / "scripts/build-chart-dependencies.sh")], check=True)
    validate_dags(ROOT / "examples/airflow-dags")
    for dag_dir in sorted((ROOT / "examples").glob("*/dags")):
        validate_dags(dag_dir)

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
            if not isinstance(app, dict) or app.get("apiVersion") != "argoproj.io/v1alpha1" or app.get("kind") != "Application":
                raise AssertionError(f"Expected an ArgoCD Application in {path}")
            jsonschema.validate(app, schema)
            if "sources" in app["spec"] or not isinstance(app["spec"].get("source"), dict):
                raise AssertionError(f"Expected a single-source ArgoCD Application in {path}")
            source = app["spec"]["source"]
            chart = ROOT
            if source.get("repoURL") != "https://github.com/nebari-dev/data-engineering-pack.git" or source.get("path") != "." or "chart" in source:
                raise AssertionError(f"Example {path} must use the pack's Git chart source")
            if not source.get("targetRevision"):
                raise AssertionError(f"Example {path} must select a Git revision")
            # Render the checkout under review with the example's inputs.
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
                # Argo CD renders again for each new revision; random Secret
                # values would replace keys and passwords in running installs.
                rerendered = subprocess.run(args, cwd=ROOT, capture_output=True,
                                            text=True, check=True).stdout
                first, second = rendered_secrets(rendered.read_text()), rendered_secrets(rerendered)
                changed = sorted(name for name in first if first[name] != second.get(name))
                if changed:
                    raise AssertionError(f"Example {path} renders random Secret values: {changed}")
            print(f"Validated {path.relative_to(ROOT)}", flush=True)


if __name__ == "__main__":
    main()
