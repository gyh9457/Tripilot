FROM node:24.12.0-bookworm-slim@sha256:7326fb2dbdce998edd72140946851be64ef4a643e8715e138ca467e8e9d92c99
WORKDIR /browser
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci && npx playwright install --with-deps chromium \
    && apt-get update && apt-get install -y --no-install-recommends libnss3-tools nftables \
    && rm -rf /var/lib/apt/lists/*
COPY backend/tests/deployment_support/browser.mjs ./browser.mjs
