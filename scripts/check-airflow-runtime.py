"""Check installed packages inside freshly built Airflow images."""

import sys
from importlib.metadata import distributions, version
from pathlib import Path
from shutil import which

from packaging.utils import canonicalize_name


def main() -> None:
    airflow_version, python_version, *required = sys.argv[1:]
    if version("apache-airflow") != airflow_version:
        sys.exit("Airflow version differs from chart")
    if sys.version_info[:2] != tuple(map(int, python_version.split("."))):
        sys.exit("Python version differs from chart constraints")
    if not which("uv"):
        sys.exit("Missing uv")

    pins = {}
    for line in (Path.home() / "constraints.txt").read_text().splitlines():
        name, _, pin = line.partition("#")[0].partition("==")
        if pin.strip():
            pins[canonicalize_name(name.strip())] = pin.strip()
    if not pins:
        sys.exit("No version pins in Airflow constraints.txt")

    packages = {canonicalize_name(name) for name in required}
    for dist in distributions():
        name = canonicalize_name(dist.name)
        if name.startswith("apache-airflow-providers-"):
            packages.add(name)
    for package in sorted(packages):
        expected = pins.get(package)
        if expected is None:
            sys.exit(f"Missing pin for {package} in Airflow constraints.txt")
        installed = version(package)
        if installed != expected:
            sys.exit(f"{package}: installed {installed}, expected {expected}")
    print(f"Verified {len(packages)} packages against Airflow constraints.txt")


if __name__ == "__main__":
    main()
