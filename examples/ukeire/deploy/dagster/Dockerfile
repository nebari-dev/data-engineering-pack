ARG UV_IMAGE=ghcr.io/astral-sh/uv:0.12.18@sha256:3adc3706091ce7c2fe595e669628caedd6d951551b92b258b7e7dbe06d9440bc
ARG PYTHON_IMAGE=python:3.12.14-slim-bookworm@sha256:392307d22300de8b5986851a12d9176dfc0fc073e65bf6523ebd7dcbeb23564e
FROM ${UV_IMAGE} AS uv
FROM ${PYTHON_IMAGE}
WORKDIR /opt/ukeire
COPY pyproject.toml uv.lock ./
ARG PYTHON_VERSION
ARG UV_VERSION
RUN --mount=from=uv,source=/uv,target=/usr/local/bin/uv \
    test "$(python --version)" = "Python ${PYTHON_VERSION}" \
    && test "$(uv self version --short)" = "${UV_VERSION}" \
    && uv sync --locked --no-dev --no-build --no-cache --no-install-project --group dagster
ENV PATH="/opt/ukeire/.venv/bin:${PATH}" PYTHONPATH="/opt/ukeire/src" HOME=/home/ukeire
RUN useradd --create-home --user-group ukeire && mkdir -p /opt/dagster/dagster_home \
    && chown ukeire:ukeire /opt/dagster/dagster_home
COPY contracts/ contracts/
COPY sql/ sql/
COPY src/ src/
USER ukeire
CMD ["python", "-c", "from dagster import Definitions; from dagster_ukeire import defs; Definitions.validate_loadable(defs)"]
