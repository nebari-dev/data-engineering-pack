#!/usr/bin/env python3
import hashlib
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parents[1]
RULES = ROOT / "ci" / "lint-rules.json"


def run(args, *, stdout=None, stderr=None, check=True):
    print("+ " + " ".join(str(arg) for arg in args), flush=True)
    return subprocess.run(args, cwd=ROOT, stdout=stdout, stderr=stderr, text=True, check=check)


def helm_template(name, args, output_path):
    with output_path.open("w") as out:
        run(["helm", "template", name, "."] + list(args), stdout=out)


def render_args(rule, common_args):
    args = []
    args.extend(rule.get("args", []))
    if rule.get("commonArgs"):
        args.extend(common_args)
    return args


def marquez_config_checksum(name, args):
    output = Path(tempfile.gettempdir()) / f"{name}.yaml"
    helm_template("checksum", args, output)
    docs = [doc for doc in yaml.safe_load_all(output.read_text()) if doc]
    config = next(doc for doc in docs if doc["kind"] == "ConfigMap"
                  and doc["metadata"]["name"] == "checksum-marquez-config")["data"]["config.yml"]
    deployment = next(doc for doc in docs if doc["kind"] == "Deployment"
                      and doc["metadata"]["name"] == "checksum-marquez")
    checksum = deployment["spec"]["template"]["metadata"].get("annotations", {}).get("checksum/config")
    if checksum != hashlib.sha256(config.encode()).hexdigest():
        raise AssertionError(f"{name}: Marquez checksum/config must be the SHA-256 of config.yml, got {checksum!r}")
    return checksum


def assert_marquez_config_checksum(common_args):
    # Marquez reads config.yml only at startup: a config change must replace
    # the pod, and an unchanged render must not.
    def retention(enabled):
        return ["--set", f"marquez.marquez.dbRetention.enabled={enabled}", *common_args]
    disabled = marquez_config_checksum("checksum-retention-disabled", retention("false"))
    if marquez_config_checksum("checksum-retention-disabled-again", retention("false")) != disabled:
        raise AssertionError("Marquez checksum/config changed between identical renders")
    if marquez_config_checksum("checksum-retention-enabled", retention("true")) == disabled:
        raise AssertionError("Marquez checksum/config did not change with the retention setting")


def assert_airflow_image_values():
    repo = "ghcr.io/nebari-dev/airflow-test"
    digest = "sha256:" + "a" * 64
    cases = (
        ("ci-smoke", ["--tag", "123", "--pull-policy", "Never"], f"{repo}:123", "Never"),
        ("production", ["--digest", digest], f"{repo}@{digest}", "IfNotPresent"),
    )
    with tempfile.TemporaryDirectory() as work:
        values = Path(work) / "image.json"
        output = Path(work) / "render.yaml"
        for profile, args, image, policy in cases:
            with values.open("w") as out:
                run([sys.executable, "scripts/build-airflow-image.py", "values",
                     "--repository", repo, *args], stdout=out)
            if json.loads(values.read_text())["airflow"]["pipPackages"]["installAtRuntime"] is not False:
                raise AssertionError(f"{profile}: prebuilt Airflow must disable runtime package installation")
            helm_template("image-pin", ["-f", f"values-{profile}.yaml", "-f", str(values)], output)
            pods = {doc["metadata"]["name"]: doc["spec"]["template"]["spec"]
                    for doc in yaml.safe_load_all(output.read_text())
                    if doc and doc["kind"] in ("Deployment", "Job")}
            api = pods["image-pin-api-server"]
            migration = pods["image-pin-run-airflow-migrations"]
            for pod, field, name in (
                (api, "containers", "api-server"),
                (api, "initContainers", "wait-for-airflow-migrations"),
                (migration, "containers", "run-airflow-migrations"),
            ):
                container = next(c for c in pod[field] if c["name"] == name)
                if (container["image"], container["imagePullPolicy"]) != (image, policy):
                    raise AssertionError(f"{profile}: {name} must use {image} with pull policy {policy}")


def assert_contains(path, needles):
    text = path.read_text()
    for needle in needles:
        if needle not in text:
            raise AssertionError(f"{path} did not contain expected text: {needle!r}")


def assert_not_contains(path, needles):
    text = path.read_text()
    for needle in needles:
        if needle in text:
            raise AssertionError(f"{path} contained forbidden text: {needle!r}")


def assert_bundled_dependencies(chart):
    lock = yaml.safe_load((chart / "Chart.lock").read_text())
    expected = sorted((dep["name"], str(dep["version"])) for dep in lock["dependencies"])
    actual = []
    for archive in sorted((chart / "charts").glob("*.tgz")):
        metadata = yaml.safe_load(run(["helm", "show", "chart", str(archive)], stdout=subprocess.PIPE).stdout)
        actual.append((metadata["name"], str(metadata["version"])))
    if sorted(actual) != expected:
        raise AssertionError(f"{chart}: bundled dependencies differ from Chart.lock: expected {expected}, got {sorted(actual)}")


def assert_bootstrap_jobs(path, release, expected):
    docs = [doc for doc in yaml.safe_load_all(path.read_text()) if doc]
    jobs = {
        doc["metadata"]["name"]: doc
        for doc in docs
        if doc["kind"] == "Job"
        and doc["metadata"].get("labels", {}).get("component")
        in ("run-airflow-migrations", "create-user-job")
    }
    expected = {f"{release}-{suffix}": str(wave) for suffix, wave in expected.items()}
    if jobs.keys() != expected.keys():
        raise AssertionError(f"{path}: expected bootstrap Jobs {sorted(expected)}, got {sorted(jobs)}")
    for name, job in jobs.items():
        annotations = job["metadata"].get("annotations", {})
        if annotations.get("argocd.argoproj.io/hook") != "Sync":
            raise AssertionError(f"{name}: expected Sync hook")
        if annotations.get("argocd.argoproj.io/sync-wave") != expected[name]:
            raise AssertionError(f"{name}: expected sync wave {expected[name]}")
        policies = set(annotations.get("argocd.argoproj.io/hook-delete-policy", "").split(","))
        if policies != {"BeforeHookCreation", "HookSucceeded"}:
            raise AssertionError(f"{name}: cleanup must recreate hooks and retain failures until retry")
        if "ttlSecondsAfterFinished" in job["spec"]:
            raise AssertionError(f"{name}: TTL cleanup must be absent")
        if any(key.startswith("helm.sh/hook") for key in annotations):
            raise AssertionError(f"{name}: Helm hook annotations must be absent")

    # Workloads that wait for migrations must sync after the migration hook.
    # In the same wave, a failed migration leaves Argo waiting forever on
    # StatefulSets that never become ready.
    migration_wave = int(expected[f"{release}-run-airflow-migrations"])
    waiting = [
        doc for doc in docs
        if doc["kind"] in ("Deployment", "StatefulSet")
        and any(container["name"] == "wait-for-airflow-migrations"
                for container in doc["spec"]["template"]["spec"].get("initContainers") or [])
    ]
    if not waiting:
        raise AssertionError(f"{path}: expected workloads waiting for Airflow migrations")
    for doc in waiting:
        wave = int(doc["metadata"].get("annotations", {}).get("argocd.argoproj.io/sync-wave", "0"))
        if wave <= migration_wave:
            raise AssertionError(f"{doc['metadata']['name']}: waits for migrations, so its sync wave "
                                 f"must be after the migration hook (wave {migration_wave}), got {wave}")

    for doc in docs:
        if (doc["kind"] == "PersistentVolumeClaim"
                and doc["metadata"].get("labels", {}).get("component") in ("dags-pvc", "logs-pvc")):
            wave = doc["metadata"].get("annotations", {}).get("argocd.argoproj.io/sync-wave", "0")
            if wave != "1":
                raise AssertionError(f"{doc['metadata']['name']}: must sync with its Airflow pods in wave 1, got {wave}")


def assert_airflow_ca_trust(path):
    deployment = next(
        (doc for doc in yaml.safe_load_all(path.read_text())
         if doc and doc["kind"] == "Deployment"
         and doc["metadata"].get("labels", {}).get("component") == "api-server"),
        None,
    )
    if deployment is None:
        raise AssertionError(f"{path}: expected Airflow API server Deployment")
    pod = deployment["spec"]["template"]["spec"]

    bundle = next(
        (volume for volume in pod.get("volumes", [])
         if volume.get("configMap", {}).get("name") == "nebari-trust-bundle"),
        {},
    )
    config_map = bundle.get("configMap", {})
    cert_file = next(
        (item["path"] for item in config_map.get("items", [])
         if item["key"] == "ca-certificates.crt"),
        None,
    )
    if config_map.get("optional", False) or not cert_file:
        raise AssertionError(f"{path}: API server must require nebari-trust-bundle key ca-certificates.crt")

    api = next(container for container in pod["containers"] if container["name"] == "api-server")
    mount = next((m for m in api.get("volumeMounts", []) if m["name"] == bundle["name"]), {})
    if not mount.get("readOnly") or "subPath" in mount or "subPathExpr" in mount:
        raise AssertionError(f"{path}: API server must mount trust bundle as read only directory")

    bundle_path = f"{mount['mountPath'].rstrip('/')}/{cert_file}"
    env = {entry["name"]: entry.get("value") for entry in api.get("env", [])}
    for name in ("REQUESTS_CA_BUNDLE", "SSL_CERT_FILE"):
        if env.get(name) != bundle_path:
            raise AssertionError(f"{path}: API server {name} must point to {bundle_path}")


def expect_failure(name, args, must_contain=()):
    out_path = Path(tempfile.gettempdir()) / f"{name}.yaml"
    err_path = Path(tempfile.gettempdir()) / f"{name}.err"
    with out_path.open("w") as out, err_path.open("w") as err:
        result = run(["helm", "template", name, "."] + args, stdout=out, stderr=err, check=False)
    if result.returncode == 0:
        raise AssertionError(f"Expected {name} to fail, but it rendered successfully")
    error = err_path.read_text()
    for needle in must_contain:
        if needle not in error:
            raise AssertionError(f"{name}: expected Helm error containing {needle!r}, got:\n{error}")
    print(error)


def write_inline_values(name, values):
    path = Path(tempfile.gettempdir()) / f"{name}.values.json"
    path.write_text(json.dumps(values, sort_keys=True))
    return path


def main():
    rules = json.loads(RULES.read_text())
    common_args = rules["commonArgs"]

    assert_bundled_dependencies(ROOT / "charts" / "marquez")
    run(["bash", "scripts/build-chart-dependencies.sh"])
    run([sys.executable, "-m", "py_compile", "files/airflow/api_server_config.py"])
    run(["helm", "lint", ".", *common_args])

    for profile in rules["renderProfiles"]:
        output = Path(tempfile.gettempdir()) / f"{profile['name']}.yaml"
        helm_template(profile["name"], render_args(profile, common_args), output)
        run(["kubeconform", "-strict", "-ignore-missing-schemas", str(output)])
        if "bootstrapJobs" in profile:
            assert_bootstrap_jobs(output, profile["name"], profile["bootstrapJobs"])
        if profile.get("checkAirflowCATrust"):
            assert_airflow_ca_trust(output)

    gitops_a = Path(tempfile.gettempdir()) / "gitops-a.yaml"
    gitops_b = Path(tempfile.gettempdir()) / "gitops-b.yaml"
    gitops_args = ["-f", "values-nebari.yaml", "-f", "values-gitops.yaml"]
    helm_template("data-eng", gitops_args, gitops_a)
    helm_template("data-eng", gitops_args, gitops_b)
    run(["diff", "-u", str(gitops_a), str(gitops_b)])

    for failure in rules["productionFailures"]:
        args = []
        if failure.get("includeProductionValues", True):
            args.extend(["-f", "values-production.yaml"])
        args.extend(render_args(failure, common_args))
        expect_failure(failure["name"], args, failure.get("mustContain", []))

    for failure in rules.get("inlineFailureValues", []):
        values_path = write_inline_values(failure["name"], failure["values"])
        args = list(failure["args"]) + ["-f", str(values_path)]
        if failure.get("commonArgs"):
            args.extend(common_args)
        expect_failure(failure["name"], args, failure.get("mustContain", []))

    assert_marquez_config_checksum(common_args)
    assert_airflow_image_values()

    for check in rules["renderChecks"]:
        output = Path(tempfile.gettempdir()) / f"{check['name']}.yaml"
        helm_template(check["name"], render_args(check, common_args), output)
        assert_contains(output, check.get("mustContain", []))
        assert_not_contains(output, check.get("mustNotContain", []))

    release_safety = rules["releaseSafety"]
    release_file = ROOT / release_safety["file"]
    assert_contains(release_file, release_safety.get("mustContain", []))
    text = release_file.read_text()
    for pattern in release_safety.get("mustNotContain", []):
        if re.search(pattern, text):
            raise AssertionError(f"{release_file} matched forbidden pattern: {pattern!r}")


if __name__ == "__main__":
    main()
