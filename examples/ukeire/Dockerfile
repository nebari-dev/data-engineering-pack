ARG UV_VERSION=0.12.18
ARG PYTHON_VERSION=3.13.15
FROM ghcr.io/astral-sh/uv:${UV_VERSION} AS uv
FROM python:${PYTHON_VERSION}-slim-bookworm
COPY --from=uv /uv /usr/local/bin/uv
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project
COPY src/ src/
COPY sql/ sql/
COPY contracts/ contracts/
ENV PATH="/app/.venv/bin:$PATH" PYTHONPATH="/app/src"
USER 10001:10001
ENTRYPOINT ["python", "-m", "contract_delivery"]
