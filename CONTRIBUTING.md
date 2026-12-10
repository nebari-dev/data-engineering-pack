# Contributing

Open an issue for a new capability or behavior change before starting a large PR.
Small fixes and documentation corrections can go straight to a PR. Bug reports
should include reproduction steps, expected behavior, and relevant versions.

Describe the problem and intended behavior, link relevant issues, and keep the
change scoped. Cover behavior changes with regression tests and update relevant
documentation. Call out compatibility or upgrade requirements.

Never commit credentials or local cluster configuration. Remove secrets and
private data from shared logs and manifests.

See [CI coverage](ci/README.md) and
[local development](https://packs.nebari.dev/data-engineering-pack/local-development/) for
setup and check details.
