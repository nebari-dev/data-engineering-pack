#!/bin/sh
set -eu

unset VIRTUAL_ENV
exec uv sync --locked --no-dev --no-install-project --no-python-downloads \
    --no-build --python "${UV_PYTHON:-$(command -v python)}" "$@"
