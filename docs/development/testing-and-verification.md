# 测试与交付验证

本文档汇总本地测试命令、CI 交付验证基线、并发正确性与容量探索，以及浏览器端到端验证。

## 快速运行测试

```bash
make test          # 运行全部测试（后端 + 前端）
make test-backend  # 仅后端
make test-frontend # 仅前端
```

### 按层级手动运行

```bash
# 后端
cd backend
uv run pytest                     # 全部测试（需要 PostgreSQL 运行中）
uv run pytest tests/unit/         # 单元测试
uv run pytest tests/integration/  # 集成测试
uv run pytest tests/e2e/          # 端到端测试

# 前端
cd frontend
npm test            # 单次运行（Vitest）
npm run test:watch  # 监听模式
```

## 交付验证基线

推送到 `main` 会自动触发 GitHub Actions 的 `Delivery verification`，也可以通过 Actions 页面的 **Run workflow** 手动运行（手动运行始终执行全量检查）。`change-scope` 会以最近一次成功的 `main` 推送为基线，通过 `scripts/ci_scope.py` 按变更路径分流：

- 纯文档、OpenSpec、代理指南或元信息（`docs/`、`openspec/`、`.agents/`、`LICENSE`、`GLOSSARY.md` 及各目录 `README.md` / `AGENTS.md` / `CLAUDE.md`）会跳过全部测试与生产镜像构建。
- 仅前端变更跳过 `backend` 和 `concurrency-verification`；仅后端变更跳过 `frontend`；仅 `Makefile` 或纯测试文件变更按需运行对应测试并跳过生产镜像构建；未识别路径默认全量执行。

命中的后端、前端、浏览器 E2E、并发验证和生产部署验证 job 并行执行；`verification` 核对所有被调度项均成功且未调度项为跳过后通过，可作为合并检查。CI 使用 Ubuntu 26.04、Python 3.14、uv 0.9.30、Node.js 24.12.0、PostgreSQL 16 及 Redis 7；依赖缓存按锁文件区分，执行锁文件一致性检查，不复用开发者的 `.env`、证书或数据库。

### 本地复查（与 CI 同口径）

先冻结安装依赖（依赖声明与锁文件不一致时会失败）：

```bash
cd backend && uv sync --locked --extra dev
cd ../frontend && npm ci
cd ..
```

> 测试会创建并删除 `DATABASE_URL_TEST` 指向数据库中的业务表，**不得指向生产或需要保留数据的数据库**。

使用独立、无持久化卷的临时容器执行迁移与完整验证（使用 55432 / 56379 端口避免与开发库冲突）：

```bash
docker run --name tripilot-verify-db --rm -d \
  -p 127.0.0.1:55432:5432 \
  -e POSTGRES_USER=tripilot -e POSTGRES_PASSWORD=tripilot \
  -e POSTGRES_DB=tripilot_test pgvector/pgvector:0.8.2-pg16
docker run --name tripilot-verify-redis --rm -d \
  -p 127.0.0.1:56379:6379 redis:7-alpine

# 确认返回 accepting connections 后继续
docker exec tripilot-verify-db pg_isready -U tripilot -d tripilot_test
docker exec tripilot-verify-db psql -U tripilot -d postgres \
  -c 'CREATE DATABASE tripilot_migration_check'

export DATABASE_URL_TEST=postgresql+asyncpg://tripilot:tripilot@127.0.0.1:55432/tripilot_test
export REDIS_URL_TEST=redis://127.0.0.1:56379/15
MIGRATION_DATABASE_URL=postgresql+asyncpg://tripilot:tripilot@127.0.0.1:55432/tripilot_migration_check \
  ./scripts/verify-migrations.sh
make verify

# 验证完成后停止并移除临时容器
docker stop tripilot-verify-db tripilot-verify-redis
```

关键约束与说明：

- `verify-migrations.sh` 必须显式指定独立迁移验证库，执行升级后核对数据库版本与仓库 head，避免测试直接建表掩盖迁移错误。
- `make verify-backend` 运行全部 pytest，`make verify-frontend` 依次运行 Vitest、ESLint 和 `next build`。
- 后端测试阻止遗漏 fake 的模型/MCP 出站调用；`Unexpected external calls` 表示遗漏测试替身。
- `REDIS_URL_TEST` 必须指向独立 loopback Redis 的数据库 15；不得使用需要保留数据的实例。
- 生成与 CI 相同的 JUnit 报告（输出到 `backend/test-results/` 与 `frontend/test-results/`，不提交到 Git）：

```bash
make verify \
  PYTEST_ARGS="--junitxml=test-results/pytest.xml" \
  VITEST_ARGS="--reporter=default --reporter=junit --outputFile=test-results/vitest.xml"
```

## 并发正确性与容量探索

`make verify-concurrency` 启动两个真实 API 进程、ARQ Worker、迁移后的临时 PostgreSQL 16、Redis 7 和可控假 LLM/MCP，验证共享接纳、用户边界、请求幂等、入队失败、执行/外部调用峰值、超时释放、SSE 断开、存储故障与容量回收。第二个 MCP 场景使用 `W=2, M=1` 独立证明 MCP 边界，无需浏览器或真实供应商凭据。

```bash
make verify-concurrency
make explore-capacity CAPACITY_LEVELS=3,6 CAPACITY_REPEAT=2
```

入口不接受个人数据库地址，每轮只创建并清理自己的随机端口容器与进程。报告输出到 `test-results/concurrency/<run-id>/`（含 `summary.json`、`scenarios.json`、`requests.csv`、日志和出站违规记录）。假服务吞吐量不能替代真实模型或生产服务器容量评估。

## 浏览器完整主路径验证（Playwright E2E）

`make verify-e2e` 使用生产构建的 Next.js、真实 FastAPI、独立 ARQ Worker、PostgreSQL 16、Redis 7 以及本地 OpenAI 兼容 / MCP 协议假服务，覆盖登录、对话澄清、实时进度、行程展示、刷新恢复、只读视图、失败恢复以及 [手机浏览器规范](../interaction/mobile-web-spec.md) 主流程。无需真实模型凭据。

要求在**没有根目录、`backend/`、`frontend/` 私有 `.env*` 文件**的干净 checkout 中运行（`.env.example` 允许保留），脚本检测到私有环境文件时会拒绝执行。

```bash
cd frontend
npx playwright install --with-deps chromium webkit  # Linux 安装浏览器及系统依赖
# macOS 可使用：npx playwright install chromium webkit
cd ..

make verify-e2e

# 定位单个场景（仍启动完整隔离环境）
make verify-e2e PLAYWRIGHT_ARGS='--grep Worker'
make verify-e2e PLAYWRIGHT_ARGS='--grep @mobile'
```

也可以使用与 GitHub Actions 相同的预装 Playwright 镜像模式：

```bash
E2E_PLAYWRIGHT_CONTAINER=1 make verify-e2e
```

报告位于 `frontend/test-results/browser-e2e/<run-id>/`（含 JUnit、HTML、失败 trace/截图/视频与各服务日志）：

```bash
cd frontend
npx playwright show-report test-results/browser-e2e/<run-id>/html-report
npx playwright show-trace test-results/browser-e2e/<run-id>/browser-artifacts/<case>/trace.zip
```

若发生硬终止导致临时容器残留，可按终端打印的 `run-id` 清理：

```bash
docker rm -fv tripilot-e2e-<run-id>-pg tripilot-e2e-<run-id>-redis
# 预装镜像模式还会创建：
docker rm -fv tripilot-e2e-<run-id>-playwright
```

## 历史验收记录（归档）

- [交付验证基线记录](../../openspec/changes/archive/2026-10-12-delivery-verification-baseline/verification.md)
- [浏览器 E2E 主路径验收记录](../../openspec/changes/archive/2026-10-12-browser-e2e-main-flow/verification.md)
- [访问与安全验收记录](../../openspec/changes/archive/2026-10-13-production-access-safety/verification.md)
