# Tripilot

AI 驱动的对话式旅行规划应用，基于 Next.js 与 FastAPI（DDD 四层架构）构建。通过多轮对话澄清旅行需求，结合 LangGraph、高德地图 MCP 与可选的旅行知识库（pgvector RAG），异步生成结构化日程，并支持对已发布方案进行局部修改与版本比较。

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
![Python 3.14+](https://img.shields.io/badge/Python-3.14%2B-3776AB?logo=python&logoColor=white)
![Next.js 16](https://img.shields.io/badge/Next.js-16-000000?logo=nextdotjs&logoColor=white)
![PostgreSQL 16](https://img.shields.io/badge/PostgreSQL-16%20%2B%20pgvector-336791?logo=postgresql&logoColor=white)

<!-- TODO: 录制演示 GIF 后取消下方注释并替换为实际文件（建议放在 docs/assets/demo.gif）
![Tripilot Demo](docs/assets/demo.gif)
-->

## 核心特性

- **多轮对话意图澄清**：按会话持久化上下文，自动识别目的地、日期、同行人与偏好，信息不足时先追问再规划，支持网络重试幂等与断线恢复。
- **异步行程编排与实时进度**：基于 LangGraph + ARQ Worker（Redis）执行后台规划，通过 SSE 推送细粒度规划进度，支持中途取消与失败重试。
- **地图工具与知识增强（可选）**：接入高德地图 MCP 查询真实 POI、路径与天气（未配置时自动退化为纯模型规划）；支持基于 PostgreSQL `pgvector` 的官方旅行知识库 RAG。
- **局部修改与版本比较**：支持针对已发布行程的指定天数或时段做局部调整，生成失败时自动保留原方案，并提供修改前后差异对比（详见 [局部修改说明](docs/partial-itinerary-revisions.md)）。
- **生产级安全与观测**：`HttpOnly` Cookie JWT 认证、写请求精确 `Origin` 校验、限流与每日模型请求配额；内置 OpenTelemetry（Jaeger + Prometheus + Grafana）链路、指标与 LLM 估算成本看板。
- **桌面端与移动端适配**：支持只读行程视图（`?readonly=1`）及移动浏览器完整规划与修改体验。

## 系统架构

```mermaid
flowchart LR
    User["浏览器（桌面 / 移动）"] -->|HTTPS + HttpOnly Cookie| Next["Next.js 16 前端"]
    Next -->|/api/v1 & SSE| API["FastAPI 后端（DDD）"]
    API --> PG[("PostgreSQL 16 + pgvector")]
    API <--> Redis[("Redis 7")]
    Redis <--> Worker["ARQ Worker + LangGraph"]
    Worker --> PG
    Worker -->|LiteLLM| LLM["OpenAI 兼容模型"]
    Worker -.->|可选| MCP["高德地图 MCP"]
    API -.->|OTLP| OTel["Jaeger / Prometheus / Grafana"]
    Worker -.->|OTLP| OTel
```

## 技术栈

| 层 | 技术 |
|---|---|
| 前端 | Next.js 16、React 19、TypeScript、Tailwind CSS v4、shadcn/ui（Base UI）、assistant-ui、Zustand |
| 后端 | Python 3.14、FastAPI、SQLModel、Alembic、DDD 四层架构 |
| 规划与异步任务 | LangGraph、LiteLLM（兼容 OpenAI）、ARQ、MCP（高德地图） |
| 数据与检索 | PostgreSQL 16（pgvector）、Redis 7 |
| 可观测性 | OpenTelemetry、Jaeger、Prometheus、Grafana |
| 包管理与测试 | uv、npm、pytest、Vitest、Playwright |

## 快速开始

### 前置条件

- **Python 3.14+** 与 [uv](https://docs.astral.sh/uv/)
- **Node.js 24.12.0+** 与 npm
- **Docker**（推荐 [OrbStack](https://orbstack.dev/) 或 Docker Desktop，用于 PostgreSQL、Redis 与本地观测栈）
- **make**（macOS / Linux 自带）
- 推荐安装 [mkcert](https://github.com/FiloSottile/mkcert) 以生成浏览器信任的本地 HTTPS 证书

### 一键启动本地开发环境

```bash
# 1. 启动 PostgreSQL 与 Redis（make setup 执行迁移时依赖数据库已启动）
make dev-db

# 2. 初始化依赖、生成 backend/.env 并执行数据库迁移
make setup

# 3. 生成随机 JWT_SECRET，并编辑 backend/.env
python3 -c 'import secrets; print(secrets.token_urlsafe(32))'
```

编辑 `backend/.env`，至少填写以下关键项：

- `JWT_SECRET`：填入上一步生成的随机字符串
- `LLM_BASE_URL` / `LLM_MODEL` / `LLM_API_KEY`：填入可用的 OpenAI 兼容模型配置
- `AMAP_MCP_KEY`：（可选）高德地图 MCP Key，留空则自动退化为纯模型生成
- `REGISTRATION_ENABLED=true`：（本地体验推荐）默认关闭自助注册；若希望通过页面注册首个测试账号，需同时复制前端配置 `cp frontend/.env.example frontend/.env.local` 并将 `NEXT_PUBLIC_REGISTRATION_ENABLED` 设为 `true`

```bash
# 4. 生成本地 HTTPS 证书（首次运行）
./scripts/setup-https.sh

# 5. 启动全部服务（DB + Redis + 观测栈 + 后端 API + Worker + 前端）
make dev
```

启动完成后：

- 应用首页：`https://localhost:3000`
- 后端 Swagger API 文档：`https://localhost:8000/docs`
- 本地观测入口：Jaeger `http://localhost:16686` / Grafana `http://localhost:3001/d/tripilot-internal-metrics`（首次默认账号 `admin` / `admin`）

> 如需分步启动、在 Git worktree 中运行或查看完整环境变量说明，请查阅 [本地开发与配置说明](docs/development/local-dev.md)。

## 项目结构

```text
Tripilot/
├── backend/          # FastAPI + DDD 后端（domain / application / infrastructure / presentation）
├── frontend/         # Next.js 16 前端（App Router + shadcn/ui）
├── deploy/           # 生产环境 Docker Compose 与 Nginx 同源 HTTPS 配置
├── scripts/          # 本地证书、迁移检查、并发/E2E 验证与单机部署脚本
├── docs/             # 架构、开发、运维与交互规范文档
├── GLOSSARY.md       # 核心领域术语表
└── Makefile          # 开发、测试与验证快捷入口
```

## 常用命令

```bash
make dev             # 启动完整本地开发环境（含观测栈）
make test            # 运行后端 pytest 与前端 Vitest
make verify          # 运行与 CI 同口径的完整静态检查、测试与构建
make verify-e2e      # 运行隔离环境的 Playwright 浏览器端到端验证
```

更多测试与验证方式（迁移校验、并发与容量探索、Playwright 容器模式等）详见 [测试与交付验证](docs/development/testing-and-verification.md)。

## 文档导航

完整目录见 [docs/README.md](docs/README.md)，按角色快速跳转：

- **开发与测试**：[本地开发与配置](docs/development/local-dev.md) · [测试与交付验证](docs/development/testing-and-verification.md)
- **架构与特性**：[系统架构与交互协议](docs/architecture.md) · [领域术语表](GLOSSARY.md) · [局部修改与版本比较](docs/partial-itinerary-revisions.md) · [旅行知识库 RAG](docs/operations/xiamen-travel-knowledge.md)
- **部署与运维**：[单机生产部署](docs/operations/single-host-deployment.md) · [单机运维说明](docs/operations/single-host-operations.md) · [访问安全与配额边界](docs/operations/access-safety.md) · [本地可观测性](docs/operations/observability.md)

## License

本项目基于 [MIT License](LICENSE) 开源。
