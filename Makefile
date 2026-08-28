.PHONY: dev dev-db dev-worker dev-backend dev-frontend install setup test test-backend test-frontend

# 启动全部服务（数据库 + Redis + 后端 + worker + 前端）
dev: dev-db
	(cd backend && uv run uvicorn src.main:app --reload --host 0.0.0.0 --port 8000 \
		--ssl-certfile ../certs/localhost.pem \
		--ssl-keyfile ../certs/localhost-key.pem) & \
	(cd backend && uv run arq src.infrastructure.jobs.worker.WorkerSettings) & \
	(cd frontend && NODE_TLS_REJECT_UNAUTHORIZED=0 npm run dev -- \
		--experimental-https \
		--experimental-https-cert ../certs/localhost.pem \
		--experimental-https-key ../certs/localhost-key.pem) & \
	wait

# 启动 PostgreSQL + Redis
dev-db:
	cd backend && docker compose up -d db redis

# 启动后台任务 worker（arq）
dev-worker:
	cd backend && uv run arq src.infrastructure.jobs.worker.WorkerSettings

# 启动后端 API（https://localhost:8000）
dev-backend:
	cd backend && uv run uvicorn src.main:app --reload --host 0.0.0.0 --port 8000 \
		--ssl-certfile ../certs/localhost.pem \
		--ssl-keyfile ../certs/localhost-key.pem

# 启动前端开发服务器（https://localhost:3000）
dev-frontend:
	cd frontend && NODE_TLS_REJECT_UNAUTHORIZED=0 npm run dev -- \
		--experimental-https \
		--experimental-https-cert ../certs/localhost.pem \
		--experimental-https-key ../certs/localhost-key.pem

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