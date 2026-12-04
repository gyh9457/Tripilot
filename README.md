# Tripilot

AI 驱动的旅行规划应用，前后端分离架构。

已发布方案支持单日/时段局部修改、失败保留原方案和修改前后比较，详见[使用及迁移说明](docs/partial-itinerary-revisions.md)。

## 项目结构

```
Tripilot/
├── AGENTS.md                 # 项目通用约定（Git 规范、编码准则）
├── CLAUDE.md                 # → AGENTS.md
├── README.md
├── docs/                     # 设计与计划文档
│   └── superpowers/
│       ├── plans/            # 实现计划
│       └── specs/            # 设计规格
├── backend/                  # FastAPI + DDD 后端
│   ├── AGENTS.md             # 后端专属规范
│   ├── pyproject.toml        # 项目元数据与依赖（uv 管理）
│   ├── .env.example          # 环境变量示例
│   ├── docker-compose.yml    # PostgreSQL 16
│   ├── alembic.ini           # 数据库迁移配置
│   ├── migrations/           # Alembic 迁移文件
│   ├── initdb/               # 容器初始化 SQL（自动创建 test DB）
│   ├── src/
│   │   ├── domain/           # 领域层：entities / value_objects / services / interfaces
│   │   ├── application/      # 应用层：use_cases
│   │   ├── infrastructure/   # 基础设施层：llm / persistence / auth
│   │   └── presentation/     # 表现层：routes / schemas
│   └── tests/                # unit / integration / e2e
└── frontend/                 # Next.js 前端
    ├── AGENTS.md             # 前端专属规范（Next.js 16）
    ├── package.json          # 依赖与脚本
    ├── .env.local            # 前端环境变量
    └── src/
        ├── app/              # App Router 页面与布局
        ├── components/       # UI 组件（shadcn/ui + 业务组件）
        ├── lib/              # API 客户端、Auth Context、工具函数
        └── types/            # TypeScript 类型定义
```

## 技术栈

| 层 | 技术 |
|---|------|
| 前端 | Next.js 16.3.1、React 19、TypeScript、Tailwind CSS v4、shadcn/ui v4（Base UI） |
| 后端 | Python 3.14、FastAPI、SQLModel、DDD（四层架构） |
| 数据库 | PostgreSQL 16（Docker Compose） |
| LLM | LiteLLM（统一调用接口，兼容 OpenAI） |
| 包管理 | uv（后端）、npm（前端） |
| 测试 | pytest + pytest-asyncio（后端）、Vitest + Testing Library（前端） |

## 本地运行完整应用

### 前置条件

- **Python 3.14+** + [uv](https://docs.astral.sh/uv/)
- **Node.js 24.12.0+** + npm（CI 固定为 24.12.0）
- **Docker**（用于 PostgreSQL；推荐 [OrbStack](https://orbstack.dev/) 或 Docker Desktop）
- **make**（macOS 自带）
- **HTTPS 证书**：运行 `./scripts/setup-https.sh` 生成（推荐安装 [mkcert](https://github.com/FiloSottile/mkcert) 以获得浏览器信任的证书）

### 首次启动

```bash
# 1. 初始化依赖和本地环境文件
make setup

# 2. 编辑 backend/.env，填入 LLM_API_KEY 和随机 JWT_SECRET
# 用以下命令生成 JWT_SECRET，将输出保存到本地 .env，勿提交或分享
python3 -c 'import secrets; print(secrets.token_urlsafe(32))'

# 3. 生成 HTTPS 证书（首次运行）
./scripts/setup-https.sh

# 4. 一键启动全部服务
make dev
```

启动后访问 https://localhost:3000 即可使用。

### 分别启动（需要时）

```bash
make dev          # 全部启动（含 Jaeger、Prometheus、Grafana）
make dev-db       # 仅 PostgreSQL
make dev-backend  # 仅后端 API（https://localhost:8000）
make dev-frontend # 仅前端（https://localhost:3000）
```

### 在 Git worktree 中启动

```bash
make worktree-dev
```

在目标 worktree 根目录执行即可；也可从任意目录运行 `make -C /path/to/worktree/Tripilot worktree-dev`。启动时会打印实际使用的工作树路径。该入口优先链接主工作区现有的 `backend/.env` 与 HTTPS 证书，首次运行时安装当前 worktree 的依赖、启动数据库并执行迁移，随后启动完整开发服务。若主工作区没有已配置的 `.env`，会从示例文件生成一份并提示填写 `LLM_API_KEY` 和随机 `JWT_SECRET` 后重试。多个 worktree 共用固定的本机端口和数据库，因此同一时间只运行其中一套服务。

### 手动启动（逐步了解每个环节）

<details>
<summary>展开查看逐步操作</summary>

#### 1. 启动后端

```bash
# 进入后端目录
cd backend

# 配置环境变量
cp .env.example .env
# 编辑 .env：配置真实 LLM_API_KEY 和随机 JWT_SECRET（生成方式见上文）

# 启动 PostgreSQL（首次运行会自动创建 tripilot_dev 和 tripilot_test 数据库）
docker compose up -d db

# 安装依赖
uv sync --extra dev

# 执行数据库迁移
uv run alembic upgrade head

# 启动 API 服务（默认 https://localhost:8000）
uv run uvicorn src.main:app --reload
```

#### 2. 启动前端

```bash
# 新开一个终端，进入前端目录
cd frontend

# 安装依赖
npm install

# 启动开发服务器（默认 https://localhost:3000）
npm run dev
```

</details>

### 3. 验证

打开浏览器访问 **https://localhost:3000**，你将被重定向到登录页。注册一个账号后即可开始使用。

**API 文档**：启动后端后访问 https://localhost:8000/api/v1/docs（Swagger UI）。

### 环境变量一览

**后端**（`backend/.env`）：

| 变量 | 说明 | 默认值 |
|------|------|--------|
| `DATABASE_URL` | 主数据库连接串 | `postgresql+asyncpg://tripilot:tripilot@localhost:5432/tripilot_dev` |
| `DATABASE_URL_TEST` | 测试数据库连接串 | `postgresql+asyncpg://tripilot:tripilot@localhost:5432/tripilot_test` |
| `JWT_SECRET` | JWT 签名密钥 | 必须显式配置随机字符串；认证服务拒绝空值和已知占位值 |
| `APP_ENV` | 运行环境，生产执行启动校验 | `development` |
| `REGISTRATION_ENABLED` | 是否允许自助注册 | `false` |
| `LLM_BASE_URL` | LLM API 地址 | 代码默认空；示例为 `https://api.openai.com/v1`，生产必须明确 HTTPS 端点 |
| `LLM_MODEL` | 模型名称 | `gpt-4o-mini` |
| `LLM_API_KEY` | LLM API 密钥 | 需填入真实 key |
| `CORS_ORIGINS` | 允许的精确前端来源 | 代码默认 `http://localhost:3000`；HTTPS 示例设 `https://localhost:3000` |
| `COOKIE_SECURE` | Cookie Secure 标志 | 代码默认 `false`；HTTPS 示例设 `true`，生产必须 `true` |
| `MODEL_USER_DAILY_LIMIT` | 本人每日实际模型请求上限（UTC 日界线） | `1000` |
| `MODEL_GLOBAL_DAILY_LIMIT` | 全局每日实际模型请求上限 | `5000` |

**前端**（`frontend/.env.local`）：

| 变量 | 说明 | 默认值 |
|------|------|--------|
| `NEXT_PUBLIC_API_URL` | 后端 API 地址 | `https://localhost:8000/api/v1` |
| `NEXT_PUBLIC_REGISTRATION_ENABLED` | 注册展示策略，构建时固定 | `false` |

## 测试

```bash
make test          # 运行全部测试（后端 + 前端）
make test-backend  # 仅后端
make test-frontend # 仅前端
```

### 手动运行（按层级）

#### 后端

```bash
cd backend
uv run pytest                     # 全部测试（需要 PostgreSQL 运行中）
uv run pytest tests/unit/          # 单元测试
uv run pytest tests/integration/   # 集成测试
uv run pytest tests/e2e/           # 端到端测试
```

#### 前端

```bash
cd frontend
npm test            # 单次运行
npm run test:watch  # 监听模式
```

### 交付验证基线

推送到 `main` 会自动触发 GitHub Actions 的 `Delivery verification`，也可以通过 Actions 页面的 **Run workflow** 手动运行。相对上一次成功验证的推送，纯文档、OpenSpec 或根目录代理指南变更会跳过生产镜像构建。需要构建的推送通过验证后，生产服务器会构建候选镜像。
后端、前端、浏览器 E2E 和生产部署验证 job 并行执行；`verification` 只有在四项都成功时通过，可作为合并检查。
日志记录实际检出的 Git SHA 和工具版本。CI 使用 Ubuntu 26.04、Python 3.14、
uv 0.9.30、Node.js 24.12.0、PostgreSQL 16 及 Redis 7；后端/前端 job 最多运行 15 分钟，浏览器 E2E 最多运行 20 分钟。
依赖下载缓存按锁文件区分，仍执行锁文件一致性检查，不复用开发者的 `.env`、证书或数据库。

本地复查使用相同检查命令。先安装依赖：

```bash
cd backend
uv sync --locked --extra dev
cd ../frontend
npm ci
cd ..
```

`uv --locked` 和 `npm ci` 在依赖声明与锁文件不一致时失败；不要用自动更新锁文件来绕过错误。
测试会创建并删除 `DATABASE_URL_TEST` 指向数据库中的业务表，**不得指向生产或需要保留数据的数据库**。
以下命令启动独立、无持久化卷的验证库，使用 55432 端口避免占用开发数据库的 5432：

```bash
docker run --name tripilot-verify-db --rm -d \
  -p 127.0.0.1:55432:5432 \
  -e POSTGRES_USER=tripilot -e POSTGRES_PASSWORD=tripilot \
  -e POSTGRES_DB=tripilot_test pgvector/pgvector:0.8.2-pg16
docker run --name tripilot-verify-redis --rm -d \
  -p 127.0.0.1:56379:6379 redis:7-alpine

# 确认返回 accepting connections 后继续；启动初期可重新执行此命令。
docker exec tripilot-verify-db pg_isready -U tripilot -d tripilot_test
docker exec tripilot-verify-db psql -U tripilot -d postgres \
  -c 'CREATE DATABASE tripilot_migration_check'

export DATABASE_URL_TEST=postgresql+asyncpg://tripilot:tripilot@127.0.0.1:55432/tripilot_test
export REDIS_URL_TEST=redis://127.0.0.1:56379/15
MIGRATION_DATABASE_URL=postgresql+asyncpg://tripilot:tripilot@127.0.0.1:55432/tripilot_migration_check \
  ./scripts/verify-migrations.sh
make verify

# 验证完成后停止并移除这两个临时容器及其中的数据。
docker stop tripilot-verify-db tripilot-verify-redis
```

`verify-migrations.sh` 必须显式指定迁移验证库，执行升级后核对数据库版本与仓库 head。
它不会创建或删除数据库。迁移库独立于 pytest 测试库，避免测试直接建表掩盖迁移错误。
`make verify-backend` 运行全部 pytest，`make verify-frontend` 依次运行 Vitest、ESLint 和
`next build`；任一命令失败会返回非零退出码。验证入口不会启动开发服务。

后端测试在应用导入前设置非敏感模型配置，并阻止遗漏 fake 的模型/MCP 出站调用；
即使业务捕获异常并降级，测试仍失败。需要验证模型或地图行为的用例应当显式提供 fake。
HTTP 流程测试使用 ASGITransport、fake 队列与状态发布，并连接真实测试 Redis 验证频率控制。
`REDIS_URL_TEST` 必须指向独立 loopback Redis 的数据库 15；不得使用需要保留数据的实例。
它们不需要独立 ARQ Worker、观测服务或付费凭据；完整流程与独立 Worker 联调由浏览器
验证覆盖。真实模型评测仍需显式单独运行。

CI 保留已产生的 JUnit 报告七天，测试失败也上传；安装、迁移、lint、构建或超时问题查看对应步骤日志。
本地可生成同样的报告：

```bash
make verify \
  PYTEST_ARGS="--junitxml=test-results/pytest.xml" \
  VITEST_ARGS="--reporter=default --reporter=junit --outputFile=test-results/vitest.xml"
```

报告位于 `backend/test-results/` 和 `frontend/test-results/`，不会提交到 Git。
锁文件错误先检查依赖声明是否与锁文件同步；数据库连接错误先检查就绪状态和端口；
`Unexpected external calls` 表示遗漏测试替身。默认 CI 使用 `npm test` 的 jsdom 配置，
不会自动切换到备用 `test:node-jsdom` 来掩盖失败。本地命令成功不能替代托管 CI 结果。
GitHub 的触发、失败汇总和报告下载验收记录见
[交付验证记录](openspec/changes/archive/2026-10-12-delivery-verification-baseline/verification.md)。

涉及接口、权限或迁移等高风险变更时，按 [独立代码评审](docs/agents/independent-code-review.md) 补做 OCR。

### 并发正确性与容量探索

`make verify-concurrency` 使用两个真实 API 进程、ARQ Worker、迁移后的临时 PostgreSQL 16、
Redis 7 和可控假 LLM/MCP。默认场景验证共享接纳、用户边界、请求幂等、入队失败、
执行/外部调用峰值、超时释放、SSE 断开、存储故障和确认旧进程退出后的容量回收。
第二个 MCP 场景使用 W=2、M=1，独立证明 MCP 边界。无需浏览器或真实供应商凭据。

沿用上文冻结安装和无私人 `.env*` 的要求，启动 Docker 后执行：

```bash
make verify-concurrency
make explore-capacity CAPACITY_LEVELS=3,6 CAPACITY_REPEAT=2
```

入口不接受个人数据库地址，每轮只创建并清理自己的随机端口容器/进程。
报告在 `test-results/concurrency/<run-id>/`，包含 `summary.json`、`scenarios.json`、
`requests.csv`、日志和出站违规记录。探索报告记录两档负载及复跑、环境/进程/配置、
成功与拒绝分类、API 分位延迟、排队/执行时间、进程及容器 CPU/内存、PG/Redis 资源观察；
缺失采样会显式标明。默认正确性场景故意注入失败，成功率不能当成可用性基准。
假服务吞吐量不能替代真实模型或服务器容量。运行参数及确认退出后的维护步骤见
[单机生产部署](docs/operations/single-host-deployment.md)。

### 浏览器完整主路径验证

`make verify-e2e` 使用生产构建的 Next.js、真实 FastAPI、独立 ARQ Worker、PostgreSQL 16
和 Redis 7，覆盖 UI 登录、首次发送创建会话、澄清日期、对话确认、真实进度、行程展示、
刷新与侧栏重新进入、只读行程，以及生成失败后恢复输入和保存失败消息。
[手机浏览器规范](docs/interaction/mobile-web-spec.md) 的主流程在移动 Chromium 和 WebKit 模拟环境中覆盖会话菜单、触屏回车换行、
重新联网后的生成恢复、行程页返回草稿及局部修改。发布前另用 iOS Safari 和 Android Chrome
真机验证中文输入法、键盘弹起、锁屏和切回前台。
LLM 和地图使用本地 OpenAI 兼容 / MCP 协议假服务；无需真实凭据，不产生模型费用。
它验证生产项目的应用集成，生产 TLS、真实供应商连通性与容量仍需部署环境单独验收。

在没有根目录、`backend/`、`frontend/` 私有 `.env*` 文件的干净 checkout 中运行
（`.env.example` 允许保留）；脚本发现私有环境文件时直接拒绝，不会改写或删除文件。
需要运行中的 Docker、Python 3.14、uv、Node 24.12.0。先按上文冻结安装两端依赖，再准备浏览器：

```bash
cd frontend
npx playwright install --with-deps chromium webkit  # Linux 安装浏览器及系统依赖
# macOS 可使用 npx playwright install chromium webkit
cd ..
make verify-e2e

# 定位单个场景（仍启动完整隔离环境）
make verify-e2e PLAYWRIGHT_ARGS='--grep Worker'
make verify-e2e PLAYWRIGHT_ARGS='--grep @mobile'
```

GitHub Actions 使用 `E2E_PLAYWRIGHT_CONTAINER=1 make verify-e2e`。入口根据锁定安装的
Playwright 版本选择官方镜像，镜像提供 Chromium、WebKit 和系统依赖。该模式也可用于本地验证，
浏览器通过仅绑定本机的端口接入测试，Playwright Test 和数据库检查继续在宿主机运行。

入口自动创建名称为 `tripilot-e2e-<run-id>-pg/redis` 的临时容器，随机端口只绑定
`127.0.0.1`，每轮使用新的空数据库和队列。数据库从 Alembic 迁移建表，测试账号通过现有
账号创建逻辑准备，浏览器通过登录界面获取 Cookie。环境变量由入口生成，不接受开发库连接串。
测试使用同 hostname 的 HTTP / 跨端口 Cookie 和精确 CORS；测试中 `COOKIE_SECURE=false`
不代表生产应关闭 Secure。运行会重建当前 checkout 的 `.next`，不要同时运行该 checkout 的开发前端。

成功、失败和可捕获中断后，入口采集日志并清理自己创建的进程及容器，不停止其他服务。
硬终止或 Docker 故障后的资源可按终端打印的 run-id 显式清理：

```bash
docker rm -fv tripilot-e2e-<run-id>-pg tripilot-e2e-<run-id>-redis
# 预装镜像模式还会创建以下容器
docker rm -fv tripilot-e2e-<run-id>-playwright
```

报告在 `frontend/test-results/browser-e2e/<run-id>/`：JUnit、HTML、失败 trace/截图/视频、
API/Worker/假服务/容器日志、调用记录、资源标识和分阶段耗时。查看 HTML 报告或失败 trace：

```bash
cd frontend
npx playwright show-report test-results/browser-e2e/<run-id>/html-report
npx playwright show-trace test-results/browser-e2e/<run-id>/browser-artifacts/<case>/trace.zip
```

CI 失败时也上传已产生的报告，保留七天。首版仅 Chromium、串行、零自动重试；启动等待上限
90 秒，单场景上限 120 秒，断言上限 15 秒。假服务的生成 gate 最长等待 30 秒，浏览器观察进度后释放。
Python 测试进程和浏览器页面请求有出站防护；遗漏替身即使被业务捕获也会使入口失败。
已有外部字体样式使用本地空样式夹具，页面采用系统回退字体；不改变业务响应或验证字体外观。
`network-violations.jsonl` 表示意外出站，`fake-records.json` 的 violations 表示夹具契约不匹配。
这不是整个 runner 的网络沙箱；依赖下载在业务测试前执行。`make verify` 保留现有快速验证入口，
浏览器验证单独运行；CI 汇总两者结果。托管 CI 验收需在授权提交和推送后取得实际运行记录。

浏览器 E2E 的本地、托管及失败恢复验收见[验证记录](openspec/changes/archive/2026-10-12-browser-e2e-main-flow/verification.md)。
访问边界验收在此基础上覆盖注册关闭、拒绝不可信来源且不写入、个人用量与本地恢复时间、
生成中途额度耗尽，以及其他已打开页面收到 401 后跳转登录；测试仍使用真实应用服务和本地供应商替身。
新增场景的实施证据见[访问与安全验证记录](openspec/changes/archive/2026-10-13-production-access-safety/verification.md)。

## 架构概要

### 后端分层

```
presentation  →  application  →  domain  ←  infrastructure
   (routes)      (use_cases)   (entities)     (persistence/llm/auth)
```

依赖方向：外层依赖内层，domain 层不依赖任何外部库。

- **domain** — 核心业务对象：Trip、User、Day、TripItem，以及 Repository 接口
- **application** — 用例编排：AuthUseCases、TripUseCases；会话规划轮次按当前用户加载持久化消息与关联 Trip，构造受限上下文并统一记录、解析和生成
- **infrastructure** — 技术实现：SQLModel 持久化、JWT 认证、LiteLLM 客户端
- **presentation** — FastAPI 路由、Pydantic schemas、依赖注入

### 前端路由

| 路由 | 权限 | 说明 |
|------|------|------|
| `/login` | 公开 | 登录表单 |
| `/register` | 公开 | 默认说明注册未开放，启用注册时显示表单 |
| `/forgot-password`、`/reset-password` | 公开 | 保留直接访问，登录页不展示找回入口 |
| `/` | 需登录 | 新建规划会话 |
| `/conversations/[id]` | 需登录 | 规划对话及已保存行程；`?readonly=1` 为只读行程视图 |

### 认证流程

- 后端使用 **httpOnly Cookie** 传递 JWT，登录/注册后 Set-Cookie
- 前端 Client Components 通过 `credentials: 'include'` 自动携带 Cookie
- 前端通过 AuthContext（`AuthProvider` + `useAuth`）管理认证状态

默认通过可信命令行开通账号，退出吊销全部既有会话。所有 API 写请求必须携带精确允许的
`Origin`，非浏览器 Cookie 客户端也需显式提供；受保护接口返回 401 后前端清理状态并进入
登录页。个人用量接口和账号菜单只展示本人实际模型请求次数；一次规划可能使用多次请求，
没有应用层输出 Token 或金额硬上限。生产配置、账号管理、使用限制与故障排查见
[访问、安全与模型使用边界](docs/operations/access-safety.md)。

### 会话上下文感知的行程规划

规划对话使用 `POST /api/v1/conversations/{conversation_id}/turns`，请求体为
`{"message_id":"<UUID>","text":"下个月去东京"}`。同一次请求的网络重试应复用
`message_id`；同 ID 不同文本返回 409。响应包含服务端解析的 `parsed`、已保存的
`user_message`/`assistant_message`，以及生成时的 `trip`（否则为 `null`）。客户端
不提交历史、结构化需求或 Trip 摘要；会话与 Trip 均按当前登录用户校验。旧
`POST /trips/parse` 仅用于无状态单轮解析，不接受 `history`；会话 UI 不再调用它，
也不再分别 append 消息和 create Trip。已完成轮次会重放原结果，避免重复解析或扣额度。
旧 parse、直接 `POST /trips` 和 generation/retry 均需 `Idempotency-Key: <UUID>`；
网络结果未知时保留原标识，通过 `GET /api/v1/operations/{operation_id}` 查询本人操作。
明确失败后用户手动重新尝试使用新标识，已有活动运行时不同标识不会覆盖它。

刷新或重新进入会话后，服务端会从该会话已保存的规划消息恢复需求；已有 Trip 时，
用目的地、日期、偏好及按天排列的项目名称/时间作为修改基线。生成失败后调用
`POST /api/v1/conversations/{conversation_id}/generation/retry`，无需请求体；后端从
该会话和 Trip 重新构造输入。规划历史最多保留最近 12 条、共 8,000 字符，单条
最多 2,000 字符；更早的细节可能被裁剪。本版没有跨会话长期记忆或严格的数据库
与 Redis 跨进程 exactly-once 保证。

## 安全与交付边界

- Cookie 认证保留 HttpOnly / SameSite=Lax，并通过写请求的精确 Origin 校验提供来源防护。
  生产启动要求 Secure=true、明确 HTTPS 来源及随机密钥；测试 HTTP 配置不得用于生产。
- 登录页隐藏找回入口，直接重置页面及后端仍保留。当前 ConsoleEmailSender 不具备生产邮件
  投递能力，尚未实现一次性重置令牌和 refresh rotation。
- 当前会话页面通过客户端请求携带 Cookie，旧的 `/trips` Server Component 页面已删除。
  TLS、可信代理链与真实供应商连通性仍需在部署环境验收。
- 依赖处置记录见本次 [安全审计](openspec/changes/archive/2026-10-13-production-access-safety/dependency-audit.md)。

## 本地可观测性：链路、指标与 LLM 估算成本

API 与 Worker 使用独立的 OpenTelemetry trace 与 metrics provider。`make dev` 默认启用两者；单独启动 API/Worker 时从 `backend/.env` 读取开关。trace 发往 Jaeger，metrics 通过 Prometheus 原生 OTLP/HTTP receiver 接收，不需要额外 Collector。降低 `OTEL_SAMPLE_RATIO` 不会降低指标计数。

```bash
make dev-observability # 启动 Jaeger、Prometheus、Grafana
```

已有 `.env` 需要补充示例中的 metrics 配置：

```env
OTEL_ENABLED=true
OTEL_EXPORTER_OTLP_ENDPOINT=http://localhost:4318/v1/traces
OTEL_METRICS_ENABLED=true
OTEL_EXPORTER_OTLP_METRICS_ENDPOINT=http://localhost:9090/api/v1/otlp/v1/metrics
OTEL_METRIC_EXPORT_INTERVAL=15000
```

本地入口：

- [Jaeger](http://localhost:16686)：使用响应头 `X-Trace-Id` 打开 trace，或在 Search 页按 `trip.id=<trip_id>` 查询。
- [Prometheus](http://localhost:9090)：查询 OTLP 接收到的指标，宿主机仅绑定 `127.0.0.1:9090`。
- [Grafana 指标看板](http://localhost:3001/d/tripilot-internal-metrics)：宿主机仅绑定 `127.0.0.1:3001`，首次使用默认 `admin` / `admin` 登录并更改密码。Prometheus datasource 和看板自动加载。

看板按 API/Worker 服务汇总 API 请求率、5xx 占比、4xx 数量和耗时，规划开始/终态与耗时，LLM 调用尝试、输入/输出 Token、模型估算美元成本、未知成本与缺失用量，以及 MCP 逻辑调用、失败、重试与耗时。数量和成本使用所选时间范围的 counter 增量，速率与分位数使用同一滚动窗口；新序列需要至少两次导出才能计算增量或速率。首次导出前已累计的调用和成本作为初始基线，通常不会计入 `increase`，因此新进程/新标签序列的区间总量可能低估。另有当前进程累计估算成本面板，包含首次导出前的已记录成本，进程重启后重置、退出进程不再显示，不代表所选时间范围的历史总额。无数据或没有可计算分母时显示无数据，不将缺失解释为零。服务资源 `service.name` 在 Prometheus 中映射为 `service_name`；查询汇总掉进程 instance。

LLM 估算成本只包含响应返回后、用量和模型价格均可确认的调用，即使随后规划失败也保留。未知价格、计算失败或缺关键用量的调用不累加金额，需结合未知成本与缺失用量面板解读。输入/输出用量分别统计可确认的一侧。成本依据锁定 LiteLLM 版本的模型价目与响应 usage，可能与最终供应商账单不同，不包括 MCP、基础设施或无法确认的调用费用。部署前应在本地用实际配置模型查询 LiteLLM `get_model_info(model=...)`，核对输入/输出 Token 单价与供应商价格，并用假响应验证 `completion_cost`；零计算结果不能单独证明模型免费，缺少价格元数据应视为未知。

Prometheus 的 `prometheus_data` 与 Grafana 的 `grafana_data` 命名卷保存历史指标和 Grafana 状态，普通停止/重启保留数据；`docker compose down -v` 会删除这些卷及数据库卷。Prometheus 默认保留 15 天。Jaeger 仍使用内存存储，重启后 trace 丢失。指标按周期导出（示例为 15 秒），进程异常退出可能丢失尚未导出的数据，因此看板不能用作计费账本。

模型标签取规范化后的配置 `LLM_MODEL`，其他请求模型统一归为 `other`，不直接采用任意响应模型名。指标只使用服务、模型、结果、错误分类等有界技术维度，不包含用户/行程/run/trace 标识或 Prompt、工具参数和响应内容。会话轮次与生成 span 仍提供 `tripilot.context.history_used`、`message_count`、`trip_included`、`truncated`、`character_count` 和 `redaction_count` 等布尔/数值属性，不记录 Prompt、消息正文、行程全文或认证信息。

## 单机生产部署

备份恢复、故障定位、更新失败与磁盘操作见[单机运维说明](docs/operations/single-host-operations.md)，本地演练与真实服务器验证分开记录。

指定版本的生产镜像、独立 Compose、同源 HTTPS、迁移准入与人工更新步骤见
[单机部署运行说明](docs/operations/single-host-deployment.md)。开发 Compose 不作为生产运行入口。
本地隔离验证与真实服务器验收分层记录，公共可信证书、实际 Linux 端口边界及真实供应商主路径仍需目标服务器验收。
