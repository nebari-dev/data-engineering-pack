"""Build and check Airflow images or generate Helm image values."""

import argparse
import json
import re
import subprocess
import tarfile
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
AIRFLOW_REPOSITORY = "https://github.com/apache/airflow.git"
AIRFLOW_COMMIT = "d598b0dce41b5718769a4162c76da183246ab84b"
DEFAULT_BASE_IMAGE = (
    "ghcr.io/apache/airflow/base/python:3.12.16-debian13-dev"
    "@sha256:696f343916948987f54df49ca17540090e455018d0f66a7d7f0d3fbcfeccf6c7"
)


def check_layers(archive: Path) -> None:
    # Files deleted in later layers still ship to customers.
    with tarfile.open(archive) as image:
        (manifest,) = json.load(image.extractfile("manifest.json"))
        if not manifest["Layers"]:
            raise SystemExit("Empty image archive")
        for name in manifest["Layers"]:
            with tarfile.open(fileobj=image.extractfile(name), mode="r|*") as layer:
                for member in layer:
                    if "msodbcsql" in (member.name + member.linkname).lower():
                        raise SystemExit(f"Microsoft ODBC driver found in {name}: {member.name}")


def build_image(args: argparse.Namespace) -> None:
    import yaml

    airflow = yaml.safe_load((ROOT / "values.yaml").read_text())["airflow"]
    version = airflow["airflowVersion"]
    packages = airflow["pipPackages"]
    constraints = packages["constraints"]
    match = re.fullmatch(r"\S+/constraints-(\d+\.\d+)\.txt", constraints)
    if not match:
        raise SystemExit("Cannot determine Python version from airflow.pipPackages.constraints")
    python_version = match.group(1)

    release = subprocess.check_output(
        ["git", "ls-remote", "--exit-code", AIRFLOW_REPOSITORY, f"refs/tags/{version}^{{}}"],
        text=True,
    ).split()[0]
    if release != AIRFLOW_COMMIT:
        raise SystemExit(f"Airflow {version} resolves to {release}, expected {AIRFLOW_COMMIT}")
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()

    # Extending Apache's published image would retain its driver layer.
    build_args = {
        "AIRFLOW_VERSION": version,
        "COMMIT_SHA": AIRFLOW_COMMIT,
        "BASE_IMAGE": args.base_image,
        "AIRFLOW_PYTHON_VERSION": python_version,
        "AIRFLOW_CONSTRAINTS_LOCATION": constraints,
        "INSTALL_MSSQL_CLIENT": "false",
    }
    platform_args = ["--platform", args.platform] if args.platform else []
    subprocess.run(
        [
            "docker", "build", "--load", "--provenance=false", "--tag", args.tag,
            *platform_args,
            "--label", "org.opencontainers.image.source=https://github.com/nebari-dev/data-engineering-pack",
            "--label", f"org.opencontainers.image.revision={revision}",
            *(f"--build-arg={key}={value}" for key, value in build_args.items()),
            f"{AIRFLOW_REPOSITORY}#{AIRFLOW_COMMIT}",
        ],
        check=True,
    )
    if args.platform:
        platform = subprocess.check_output(
            ["docker", "image", "inspect", "--format", "{{.Os}}/{{.Architecture}}", args.tag],
            text=True,
        ).strip()
        if platform != args.platform:
            raise SystemExit(f"{args.tag}: expected platform {args.platform}, got {platform}")

    subprocess.run(
        [
            "docker", "run", *platform_args, "--rm", "-i", "--network", "none", "--entrypoint", "python",
            args.tag, "-", version, python_version,
            *packages["base"], "apache-airflow-providers-celery", "authlib", "redis",
        ],
        input=Path(__file__).with_name("check-airflow-runtime.py").read_bytes(),
        check=True,
    )
    with tempfile.TemporaryDirectory() as work:
        archive = args.archive or Path(work) / "image.tar"
        subprocess.run(["docker", "image", "save", "--output", archive, args.tag], check=True)
        check_layers(archive)


def write_values(args: argparse.Namespace) -> None:
    image = {"repository": args.repository, "tag": args.tag, "digest": args.digest}
    if args.pull_policy is not None:
        image["pullPolicy"] = args.pull_policy

    airflow = {
        "defaultAirflowRepository": args.repository,
        "defaultAirflowDigest": args.digest,
        "images": {"airflow": image, "useDefaultImageForMigration": True},
        "pipPackages": {"installAtRuntime": False},
    }
    if args.tag is not None:
        airflow["defaultAirflowTag"] = args.tag
    print(json.dumps({"airflow": airflow}, indent=2))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    build = commands.add_parser("build", help="Build and check an Airflow image")
    build.add_argument("--tag", default="de-airflow:local")
    build.add_argument("--platform", help="Target platform as os/arch")
    build.add_argument("--base-image", default=DEFAULT_BASE_IMAGE, help="Airflow Python base image")
    build.add_argument("--archive", type=Path, help="Keep Docker archive for publication")

    values = commands.add_parser("values", help="Write Helm values for prebuilt Airflow as JSON")
    values.add_argument("--repository", required=True)
    pin = values.add_mutually_exclusive_group(required=True)
    pin.add_argument("--tag")
    pin.add_argument("--digest")
    values.add_argument("--pull-policy", choices=("Always", "IfNotPresent", "Never"))
    args = parser.parse_args()

    if args.command == "build":
        build_image(args)
        return
    if not args.repository or ":" in args.repository.rsplit("/", 1)[-1] or "@" in args.repository:
        values.error("--repository requires an image repository without a tag or digest")
    if args.tag is not None and not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,127}", args.tag):
        values.error("--tag requires a valid image tag")
    if args.digest is not None and not re.fullmatch(r"sha256:[0-9a-f]{64}", args.digest):
        values.error("--digest requires a SHA256 image digest")
    write_values(args)


if __name__ == "__main__":
    main()
