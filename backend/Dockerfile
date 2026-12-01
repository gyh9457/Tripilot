# Digest-pinned base references are supplied by the release build entry point.
ARG PYTHON_IMAGE=python:3.14.3-slim-bookworm@sha256:f21c0d5a44c56805654c15abccc1b2fd576c8d93aca0a3f74b4aba2dc92510e2
ARG UV_IMAGE=ghcr.io/astral-sh/uv:0.9.30@sha256:538e0b39736e7feae937a65983e49d2ab75e1559d35041f9878b7b7e51de91e4
FROM ${UV_IMAGE} AS uv
FROM ${PYTHON_IMAGE} AS dependencies
COPY --from=uv /uv /usr/local/bin/uv
WORKDIR /app
ENV UV_PYTHON_DOWNLOADS=never UV_LINK_MODE=copy UV_COMPILE_BYTECODE=1
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    UV_CONCURRENT_DOWNLOADS=4 UV_HTTP_TIMEOUT=90 UV_HTTP_RETRIES=2 \
    uv sync --locked --no-dev --no-default-groups --no-install-project

FROM ${PYTHON_IMAGE} AS runtime
ARG SERVICE_VERSION=unknown
ENV SERVICE_VERSION=${SERVICE_VERSION}
ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    LITELLM_LOCAL_MODEL_COST_MAP=True
WORKDIR /app
RUN groupadd --gid 10001 tripilot && useradd --uid 10001 --gid tripilot --no-create-home tripilot
COPY --from=dependencies --chown=tripilot:tripilot /app/.venv /app/.venv
COPY --chown=tripilot:tripilot src ./src
COPY --chown=tripilot:tripilot migrations ./migrations
COPY --chown=tripilot:tripilot alembic.ini ./alembic.ini
COPY --chown=tripilot:tripilot evals/travel_knowledge ./evals/travel_knowledge
COPY --chown=tripilot:tripilot evals/prompt_tracking.py ./evals/prompt_tracking.py
COPY --chown=tripilot:tripilot knowledge ./knowledge
RUN mkdir -p /app/var/knowledge-evals && chown -R tripilot:tripilot /app/var
USER 10001:10001
EXPOSE 8000
CMD ["uvicorn", "src.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]
