# delivery-verification-baseline — Design

## Context

当前根目录 `make test` 依次运行 `backend/` 的 pytest 和 `frontend/` 的 Vitest。后端包含 unit、integration、e2e 三层，已有 Eval v1 的契约测试；e2e 使用 HTTPX ASGITransport、fake planner/queue/Redis，并不启动真实浏览器或独立 ARQ Worker。数据库夹具对 `DATABASE_URL_TEST` 指向的数据库逐测试执行 `SQLModel.metadata.create_all/drop_all`。

前端已经提供 `npm test`、`npm run lint`、`npm run build`，默认 Vitest 环境为 jsdom；备用 `test:node-jsdom` 用于受限环境。前端锁文件与后端 `uv.lock` 已入库。README 写 Node.js 20+，实际 `package.json` 要求 Node >=24.12.0，Volta 固定 24.12.0；后端要求 Python >=3.14。仓库没有 `.github/workflows/`，当前工作树没有 Git remote，因此能先交付工作流和本地验证入口，实际托管运行需要接入 GitHub 仓库。

## Goals / Non-Goals

**Goals:** 从干净环境运行现有完整测试、前端 lint 与生产构建；独立验证空库迁移；发现遗漏的真实模型/MCP 调用；让每次结果与代码版本关联，并提供对应的本地复查方式。

**Non-Goals:** 浏览器完整主路径、独立 API/Worker 联调和负载测试由对应验收能力承担；本 change 不提供生产应用镜像、云服务器发布或真实模型质量评测。这里明确边界是为了避免将现有 HTTP 流程测试的通过误称为完整公网交付验证。

## Decisions

### 1. 使用 GitHub Actions，分开后端与前端检查

新增 `.github/workflows/verify.yml`，在 `push`、`pull_request` 和 `workflow_dispatch` 执行。不假定主分支叫 main 或 master，不使用会使必需检查缺失的路径过滤。两条 job 分别运行后端和前端；增加 `verification` 汇总 job，使用 `always()` 检查依赖结果，只有两条 job 都成功才返回成功，失败、取消或跳过均不能显示绿色通过。

采用固定的 Linux runner 系列（Ubuntu 24.04），Python 3.14、Node.js 24.12.0 和 uv 0.9.30；uv 版本已在干净 Linux 环境验证与现有锁文件兼容，所用 action 固定到完整 commit SHA，并在旁注明版本。Python 3.14 的补丁版本由安装器选择，运行日志记录实际 Python、uv、Node、npm 和 Git SHA；更新运行版本时必须同时复查前端版本声明与 README。工作流只需 `contents: read`，不注入仓库 secrets。相同 PR/ref 的新运行取消旧运行，job 设置 15 分钟上限。

当前没有 remote，工作流在本地可验证结构与命令；端到端的 GitHub Actions 成功、故意失败和手动触发记录必须在托管仓库上取得。不得以本地命令成功代替这项验收，也不在实施中擅自推送或修改仓库保护设置。维护者接入后可把稳定的 `verification` 检查设为合并门槛。

### 2. 本地与 CI 复用明确的验证入口

保留现有开发启动和 `make test` 入口，在根 Makefile 增加 `verify-backend`、`verify-frontend` 和聚合 `verify`。这些入口假定依赖已按锁文件安装，后端数据库已经就绪；不自动复制 `.env.example`、生成证书或启动观测服务。

- 后端完整测试：`cd backend && uv run --locked --extra dev pytest`。
- 前端：`cd frontend && npm test && npm run lint && npm run build`；各命令独立显示日志，任一非零退出使入口失败。
- 依赖安装：后端 `uv sync --locked --extra dev`，前端 `npm ci`。`--locked` 校验依赖声明与锁文件一致；仅使用 `--frozen` 会跳过锁文件新鲜度检查，不能满足本 change 的要求。安装不得改写锁文件。
- `make verify` 顺序调用两端入口，CI 可并行执行两个 job，并额外生成测试报告。

本地命令需要与 CI 相同的非敏感测试配置，README 明确列出，不从个人 `.env` 继承真实模型配置。当前后端还有 Ruff、basedpyright，前端还有 Prettier；本次静态检查门槛选择现有 `npm run lint`，生产构建负责前端构建期类型校验。现有工具可以继续本地使用，不因本 change 引入全仓库格式化或额外类型整改。若现有必需检查有历史失败，逐项报告，只修复使该检查成立的具体问题，不削弱检查或整体替换为备用测试模式。

### 3. 专用 PostgreSQL 及独立迁移检查

后端 job 启动 PostgreSQL 16 service，配置 healthcheck，使用验证专用账号与 `tripilot_test` 数据库，映射到 runner 的 localhost。直接向 job 注入 `DATABASE_URL_TEST`；现有根 conftest 会在导入持久化模块前将 `DATABASE_URL` 指向该测试库。pytest 保持串行执行，不引入 xdist，以免 create_all/drop_all 夹具互相清理数据。现有 Redis 测试采用 fake，因此本次不启动真实 Redis、Worker 或观测服务。

单独创建 `tripilot_migration_check` 空库，使用 service 容器内的 psql 创建，避免依赖 runner 隐含安装的客户端。增加 `scripts/verify-migrations.sh`，必须由调用者显式提供 `MIGRATION_DATABASE_URL`，缺失时退出；该脚本只对已经准备好的库执行迁移与版本核对，不创建/删除数据库，不退回开发默认连接串。运行 `uv run --locked --extra dev alembic upgrade head` 后，通过 Alembic ScriptDirectory 和数据库 MigrationContext 比较实际 heads 与仓库 heads，不通过文本 grep 判断。将此 URL 作为子进程的 `DATABASE_URL`，不修改调用者的环境配置。

迁移检查放在测试前，且使用不同数据库。测试清表不会删除迁移检查结果，迁移也不会因测试 fixture 直接建表而掩盖失败。README 提供创建独立空库、调用脚本及清理该库的显式步骤，警示测试夹具会删除指定测试库中的业务表。CI 每次使用 service 的新数据目录，保证迁移验收起点为空库。

### 4. 在测试边界阻止意外真实调用

在 `backend/tests/conftest.py` 导入应用模块前设置非敏感测试环境：LLM 使用测试 key 和 localhost 的不可用测试 endpoint，AMAP key 为空，trace/metrics 导出默认关闭，`COOKIE_SECURE=false` 配合现有 HTTP 测试客户端，`LITELLM_LOCAL_MODEL_COST_MAP=True` 使用随依赖交付的价格表。CI 不配置真实供应商凭据，已有 Eval 契约测试仍包含在普通 pytest 中，不执行真实模型评测命令。

添加 function-scoped autouse fixture，默认阻止当前真实出站边界：`src.infrastructure.llm.client.acompletion` 和 `src.infrastructure.llm.mcp_bridge.streamable_http_client`。测试可像现在一样通过 monkeypatch 或依赖注入提供 fake；guard 先记录尝试再抛异常，并在 fixture teardown 检查尝试记录，确保 MCP 的宽泛异常捕获/降级不能把遗漏 mock 变成成功测试。阻止函数在调用底层 transport 前执行，不发送真实请求。

防护只针对当前应用的模型/MCP 边界，不拦截依赖下载、数据库访问或 HTTPX ASGITransport；新增其他出站实现时需要同步扩展测试防护。为 guard 写最小回归用例，验证无替身时失败、业务捕获异常后仍失败、显式 fake 正常通过；不新增应用运行时的 fake 模式。邮件路径继续使用已有 FakeEmailSender 或 ConsoleEmailSender，不接入邮件供应商。

### 5. 结果、失败诊断和文档

后端生成 pytest JUnit 报告，前端使用 Vitest 支持的 JUnit reporter，继续保留默认文本输出。报告写入仓库忽略的结果目录，上传步骤使用 `if: always()`，存在的报告即使测试失败也保留七天；未生成报告时明确显示无文件，不制造成功报告。安装、迁移、lint、构建和超时通过 Actions 的分步日志定位。

测试、lint 与 build 的 exit code 必须向上传递，不使用 `continue-on-error`、`|| true` 或临时排除失败测试。普通测试使用默认 Vitest 配置；备用 node-jsdom 仅在实际诊断中使用，不自动重试掩盖失败。

README 修正 Python/Node 版本说明，列出 CI 检查、冻结依赖安装、数据库准备、迁移验证、`make verify`、报告位置与故障排查。清楚标注 backend/e2e 是 HTTP 客户端测试，不能证明浏览器、真实 Worker 和部署入口可用。避免将 CI 当作密钥存储或使用生产连接串。

## Files

- Create: `.github/workflows/verify.yml` — 自动验证、结果汇总与报告上传。
- Create: `scripts/verify-migrations.sh` — 显式数据库目标上的迁移与版本检查。
- Modify: `Makefile` — 本地验证入口。
- Modify: `backend/tests/conftest.py` — 测试配置与外部出站防护。
- Create: `backend/tests/unit/test_external_call_guard.py` — 防护行为回归验证，必要时通过子 pytest 验证 teardown 失败。
- Modify: 根目录及前后端 `.gitignore` 中对应的报告目录规则。
- Modify: `README.md` — 版本、命令、隔离数据库和结果说明。
- 如门槛暴露真实失败，仅修改相关失败点及其回归测试；记录原因和实际验证结果。

## Delivery / Acceptance

1. 干净环境中冻结安装成功，现有全部后端测试与前端测试、lint、生产构建通过。
2. 独立空库能迁移到当前 head；迁移脚本缺少目标 URL 或迁移版本不符时非零退出。
3. 故意遗漏模型或 MCP 替身时，在出站前失败；即使业务捕获异常仍报告失败。正常 fake 和数据库测试继续通过。
4. 接入 GitHub 后，push/PR 自动运行，手动运行采用相同门槛；一次成功及一次可控失败证明汇总状态、日志与报告行为。每次运行关联实际 Git SHA。
5. README 的本地步骤可复查同一基线。实现结束报告实际命令及结果，提交前等待用户同意。

## Risks / Trade-offs

- 历史 lint 或构建问题的数量尚未实际测量。实现开始先跑基线；若需要大范围整改，展示失败清单后再确认整改范围，不能通过降级门槛制造绿色结果。
- 当前数据库测试串行创建和删除表，速度可能成为后端 job 耗时来源。首版先测量，不预先改造整个测试数据生命周期。
- 外部调用 guard 保护当前应用边界，需要有证明 guard 自身有效的失败样例；它不是对未来任意网络调用的通用沙箱。
- runner 与包仓库下载仍依赖网络，安装失败属于验证环境失败，不能归因为业务测试失败。缓存只能加速安装，必须以锁文件作为缓存键并保持冻结安装。
