#!/usr/bin/env bash
set -euo pipefail

if [[ "${RUNNER_ENVIRONMENT:-}" != github-hosted || "${RUNNER_OS:-}" != Linux ]]; then
  echo "SDK cleanup runs only on GitHub-hosted Linux runners" >&2
  exit 1
fi

required_gib=20
required_bytes=$((required_gib * 1024 ** 3))

available_bytes() {
  df --output=avail -B1 /var/lib/docker | tail -1
}

df -h /var/lib/docker
available=$(available_bytes)
# Remove Android SDK last because cleanup takes longest.
for sdk in /usr/share/dotnet /opt/hostedtoolcache/CodeQL /usr/local/lib/android; do
  if (( available >= required_bytes )); then
    break
  fi
  sudo rm -rf "$sdk"
  available=$(available_bytes)
done

df -h /var/lib/docker
if (( available < required_bytes )); then
  echo "Need at least ${required_gib} GiB free on Docker filesystem" >&2
  exit 1
fi
