.PHONY: dev dev-db dev-observability dev-worker dev-backend dev-frontend worktree-dev install setup test test-backend test-frontend verify verify-backend verify-frontend verify-e2e verify-concurrency explore-capacity

# CI passes JUnit reporter options through these same local entry points.
PYTEST_ARGS ?=
VITEST_ARGS ?=

# 后端只访问国内端点（dashscope / mcp.amap.com）与 localhost，不需要系统 HTTP 代理。
# 若用户终端导了代理（如 ~/.zshrc 的 Clash 7890）且代理未运行，LLM 调用会 Connection refused。
# 启动后端/worker 时显式清掉代理环境变量，避免继承失效的代理。
UNPROXY = env -u http_proxy -u https_proxy -u all_proxy -u HTTP_PROXY -u HTTPS_PROXY -u ALL_PROXY

# 启动全部服务（数据库 + Redis + Jaeger + Prometheus + Grafana + 后端 + worker + 前端）
dev: dev-db dev-observability
	(cd backend && $(UNPROXY) OTEL_ENABLED=true OTEL_METRICS_ENABLED=true uv run uvicorn src.main:app --reload --host 0.0.0.0 --port 8000 \
		--ssl-certfile ../certs/localhost.pem \
		--ssl-keyfile ../certs/localhost-key.pem) & \
	(cd backend && $(UNPROXY) OTEL_ENABLED=true OTEL_METRICS_ENABLED=true uv run arq src.infrastructure.jobs.worker.WorkerSettings) & \
	(cd frontend && npm run dev -- \
		--experimental-https \
		--experimental-https-cert ../certs/localhost.pem \
		--experimental-https-key ../certs/localhost-key.pem) & \
	wait

# 启动 PostgreSQL + Redis
dev-db:
	cd backend && docker compose up -d db redis

# 启动本地 Jaeger、Prometheus 和 Grafana
dev-observability:
	cd backend && docker compose --profile observability up -d jaeger prometheus grafana

# 启动后台任务 worker（arq）
dev-worker:
	cd backend && $(UNPROXY) uv run arq src.infrastructure.jobs.worker.WorkerSettings

# 启动后端 API（https://localhost:8000）
dev-backend:
	cd backend && $(UNPROXY) uv run uvicorn src.main:app --reload --host 0.0.0.0 --port 8000 \
		--ssl-certfile ../certs/localhost.pem \
		--ssl-keyfile ../certs/localhost-key.pem

# 启动前端开发服务器（https://localhost:3000）
dev-frontend:
	cd frontend && npm run dev -- \
		--experimental-https \
		--experimental-https-cert ../certs/localhost.pem \
		--experimental-https-key ../certs/localhost-key.pem

# 在独立 worktree 中补齐本地环境并启动整套开发服务。
worktree-dev:
	@./scripts/worktree-dev.sh

# 安装全部依赖
install:
	cd backend && uv sync --extra dev
	cd frontend && npm install

# 首次初始化（配置 .env、安装依赖、执行迁移）
setup:
	@test -f backend/.env || cp backend/.env.example backend/.env
	cd backend && uv sync --extra dev && uv run alembic upgrade head
	cd frontend && npm install

# 运行全部测试
test: test-backend test-frontend

test-backend:
	cd backend && uv run pytest

test-frontend:
	cd frontend && npm test

# Requires locked dependencies and a dedicated PostgreSQL test database.
verify: verify-backend verify-frontend

# Builds and runs the real application with isolated data and local supplier fakes.
verify-e2e:
	./scripts/verify-browser-e2e.sh $(PLAYWRIGHT_ARGS)

verify-backend:
	cd backend && uv run --locked --extra dev pytest $(PYTEST_ARGS)

verify-frontend:
	cd frontend && npm test -- $(VITEST_ARGS)
	cd frontend && npm run lint
	cd frontend && npm run build

# Dedicated containers and protocol fakes; never connect to application data.
verify-concurrency:
	backend/.venv/bin/python scripts/verify-concurrency.py
	backend/.venv/bin/python scripts/verify-concurrency.py --profile mcp

# Fake-service measurements are not a real-provider capacity commitment.
CAPACITY_LEVELS ?= 3,6
CAPACITY_REPEAT ?= 1
explore-capacity:
	backend/.venv/bin/python scripts/verify-concurrency.py --explore --levels "$(CAPACITY_LEVELS)" --repeat "$(CAPACITY_REPEAT)"
