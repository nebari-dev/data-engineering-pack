#!/usr/bin/env python3
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path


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


def expect_failure(name, args):
    out_path = Path(tempfile.gettempdir()) / f"{name}.yaml"
    err_path = Path(tempfile.gettempdir()) / f"{name}.err"
    with out_path.open("w") as out, err_path.open("w") as err:
        result = run(["helm", "template", name, "."] + args, stdout=out, stderr=err, check=False)
    if result.returncode == 0:
        raise AssertionError(f"Expected {name} to fail, but it rendered successfully")
    print(err_path.read_text())


def write_inline_values(name, values):
    path = Path(tempfile.gettempdir()) / f"{name}.values.json"
    path.write_text(json.dumps(values, sort_keys=True))
    return path


def main():
    rules = json.loads(RULES.read_text())
    common_args = rules["commonArgs"]

    run(["helm", "repo", "add", "apache-airflow", "https://airflow.apache.org", "--force-update"])
    run(["helm", "repo", "add", "bitnami", "https://charts.bitnami.com/bitnami", "--force-update"])
    run(["helm", "dependency", "build", "charts/marquez"])
    run(["helm", "dependency", "build", "."])
    run([sys.executable, "-m", "py_compile", "files/airflow/api_server_config.py"])
    run(["helm", "lint", ".", *common_args])

    for profile in rules["renderProfiles"]:
        output = Path(tempfile.gettempdir()) / f"{profile['name']}.yaml"
        helm_template(profile["name"], render_args(profile, common_args), output)
        run(["kubeconform", "-strict", "-ignore-missing-schemas", str(output)])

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
        args.extend(failure["args"])
        expect_failure(failure["name"], args)

    for failure in rules.get("inlineFailureValues", []):
        values_path = write_inline_values(failure["name"], failure["values"])
        args = list(failure["args"]) + ["-f", str(values_path)]
        if failure.get("commonArgs"):
            args.extend(common_args)
        expect_failure(failure["name"], args)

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
