ARG PYTHON_VERSION
ARG UV_VERSION
FROM ghcr.io/astral-sh/uv:${UV_VERSION} AS uv
FROM python:${PYTHON_VERSION}-slim-bookworm
WORKDIR /opt/ukeire
COPY pyproject.toml uv.lock ./
RUN --mount=from=uv,source=/uv,target=/usr/local/bin/uv \
    uv sync --locked --no-dev --no-build --no-cache --no-install-project --group dagster
ENV PATH="/opt/ukeire/.venv/bin:${PATH}" PYTHONPATH="/opt/ukeire/src" HOME=/home/ukeire
RUN useradd --create-home --user-group ukeire && mkdir -p /opt/dagster/dagster_home \
    && chown ukeire:ukeire /opt/dagster/dagster_home
COPY contracts/ contracts/
COPY sql/ sql/
COPY src/ src/
USER ukeire
CMD ["python", "-c", "from dagster import Definitions; from dagster_ukeire import defs; Definitions.validate_loadable(defs)"]
