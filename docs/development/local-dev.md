# 本地开发与配置说明

本文档补充根目录 [README.md](../../README.md#快速开始) 之外的本地开发方式、Git worktree 启动流程以及详细环境变量说明。

## 分别启动服务

除 `make dev` 一键启动全部服务外，也可以按需分别启动：

```bash
make dev-db            # 仅 PostgreSQL + Redis
make dev-observability # 仅 Jaeger + Prometheus + Grafana
make dev-backend       # 仅后端 API（https://localhost:8000）
make dev-worker        # 仅后台 ARQ Worker
make dev-frontend      # 仅前端开发服务器（https://localhost:3000）
```

> 本地 API 文档（Swagger UI）：启动后端后访问 `https://localhost:8000/docs`。

## 手动分步启动

先在仓库根目录生成本地 HTTPS 证书（首次运行）：

```bash
./scripts/setup-https.sh
```

### 1. 启动后端与 Worker

```bash
cd backend

# 配置环境变量
cp .env.example .env
# 编辑 .env：填写真实 LLM_API_KEY 和随机 JWT_SECRET
# 本地开发若希望通过页面自助注册，将 REGISTRATION_ENABLED=true

# 启动 PostgreSQL 与 Redis（首次运行会自动创建 tripilot_dev 和 tripilot_test 数据库）
docker compose up -d db redis

# 安装依赖并执行数据库迁移
uv sync --extra dev
uv run alembic upgrade head

# 启动 API 服务（配合已生成的本地 HTTPS 证书）
uv run uvicorn src.main:app --reload --host 0.0.0.0 --port 8000 \
  --ssl-certfile ../certs/localhost.pem \
  --ssl-keyfile ../certs/localhost-key.pem
```

另开一个终端启动 ARQ Worker（异步行程生成依赖 Worker）：

```bash
cd backend
uv run arq src.infrastructure.jobs.worker.WorkerSettings
```

### 2. 启动前端

```bash
cd frontend
npm install

# 如需调整前端环境变量（例如本地开启页面自助注册），先复制示例文件：
cp .env.example .env.local
# 若本地开启了页面自助注册，将 NEXT_PUBLIC_REGISTRATION_ENABLED 设为 true

npm run dev -- \
  --experimental-https \
  --experimental-https-cert ../certs/localhost.pem \
  --experimental-https-key ../certs/localhost-key.pem
```

## 在 Git worktree 中启动

```bash
make worktree-dev
```

在目标 worktree 根目录执行即可；也可从任意目录运行 `make -C /path/to/worktree/Tripilot worktree-dev`。启动时会打印实际使用的工作树路径。

该入口优先链接主工作区现有的 `backend/.env` 与 HTTPS 证书，首次运行时安装当前 worktree 的依赖、启动数据库并执行迁移，随后启动完整开发服务。若主工作区没有已配置的 `.env`，会从示例文件生成一份并提示填写 `LLM_API_KEY` 和随机 `JWT_SECRET` 后重试。多个 worktree 共用固定的本机端口和数据库，因此同一时间只运行其中一套服务。

## 环境变量说明

完整示例与默认值以 [backend/.env.example](../../backend/.env.example) 为准。以下为常用核心项：

### 后端（`backend/.env`）

| 分组 | 变量 | 说明 | 示例 / 默认值 |
|---|---|---|---|
| 基础与数据 | `DATABASE_URL` | 主数据库连接串 | `postgresql+asyncpg://tripilot:tripilot@localhost:5432/tripilot_dev` |
| 基础与数据 | `DATABASE_URL_TEST` | 测试数据库连接串 | `postgresql+asyncpg://tripilot:tripilot@localhost:5432/tripilot_test` |
| 基础与数据 | `REDIS_URL` | Redis 连接串（ARQ 队列、SSE 进度、限流） | `redis://localhost:6379` |
| 认证与安全 | `APP_ENV` | 运行环境；`production` 执行严格启动校验 | `development` |
| 认证与安全 | `JWT_SECRET` | JWT 签名密钥（拒绝空值和占位值） | `python3 -c 'import secrets; print(secrets.token_urlsafe(32))'` |
| 认证与安全 | `REGISTRATION_ENABLED` | 是否允许页面自助注册 | `false`（本地开发可设 `true`） |
| 认证与安全 | `CORS_ORIGINS` / `FRONTEND_URL` | 允许的精确前端来源 | `https://localhost:3000` |
| 认证与安全 | `COOKIE_SECURE` | Cookie `Secure` 标志（HTTPS/生产必须 `true`） | `true` |
| 模型与地图 | `LLM_BASE_URL` | OpenAI 兼容 LLM API 地址 | `https://api.openai.com/v1` |
| 模型与地图 | `LLM_MODEL` | 模型名称 | `gpt-4o-mini` |
| 模型与地图 | `LLM_API_KEY` | LLM API 密钥 | 需填入真实 Key |
| 模型与地图 | `AMAP_MCP_KEY` | 高德地图 MCP Key（留空则退化为纯模型生成） | 空 |
| 配额与限流 | `MODEL_USER_DAILY_LIMIT` | 单用户每日实际模型请求上限（UTC 日界线） | `1000` |
| 配额与限流 | `MODEL_GLOBAL_DAILY_LIMIT` | 全局每日实际模型请求上限 | `5000` |
| 知识库 RAG | `KNOWLEDGE_ENABLED` | 是否启用 pgvector 官方旅行知识库检索 | `false` |
| 知识库 RAG | `EMBEDDING_*` | Embedding 提供商、地址、模型与维度配置 | 见 `.env.example` |
| 可观测性 | `OTEL_ENABLED` / `OTEL_METRICS_ENABLED` | OpenTelemetry Trace / Metrics 开关 | `true`（`make dev` 默认开启） |

### 前端（`frontend/.env.local`）

| 变量 | 说明 | 默认值 |
|---|---|---|
| `NEXT_PUBLIC_API_URL` | 后端 API 地址 | `https://localhost:8000/api/v1` |
| `NEXT_PUBLIC_REGISTRATION_ENABLED` | 前端注册表单展示开关（构建时固定） | `false` |
