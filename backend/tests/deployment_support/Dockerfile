ARG BACKEND_IMAGE
FROM ${BACKEND_IMAGE}
USER root
RUN apt-get update && apt-get install -y --no-install-recommends nftables iproute2 openssl ca-certificates \
    && rm -rf /var/lib/apt/lists/*
COPY backend/tests/browser_support /fixtures/tests/browser_support
COPY backend/tests/concurrency_support /fixtures/tests/concurrency_support
COPY backend/tests/deployment_support /fixtures/tests/deployment_support
RUN touch /fixtures/tests/__init__.py
ENV PYTHONPATH=/fixtures
