#!/usr/bin/env python3
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path


DEMO_DIR = Path(__file__).resolve().parents[1]
DASHBOARD_DIR = DEMO_DIR / "dashboard"
STATE_FILE = DASHBOARD_DIR / "state.json"


def main() -> int:
    env = os.environ.copy()
    command = ["bash", str(DEMO_DIR / "scripts" / "store.sh"), "dashboard-state"]
    result = subprocess.run(
        command,
        cwd=DEMO_DIR,
        env=env,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    if result.returncode != 0:
        sys.stderr.write(result.stderr)
        return result.returncode

    state = json.loads(result.stdout)
    DASHBOARD_DIR.mkdir(exist_ok=True)
    with tempfile.NamedTemporaryFile(
        "w",
        encoding="utf-8",
        dir=DASHBOARD_DIR,
        delete=False,
    ) as handle:
        json.dump(state, handle, indent=2, sort_keys=True)
        handle.write("\n")
        temporary_name = handle.name
    Path(temporary_name).replace(STATE_FILE)
    print(f"Wrote {STATE_FILE}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
