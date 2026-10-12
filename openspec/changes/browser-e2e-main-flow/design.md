# browser-e2e-main-flow — Design

## Context

现有 `backend/tests/e2e/` 使用 HTTPX ASGITransport 和测试替身，不启动浏览器或独立 Worker。前端使用 Vitest/jsdom，已有 `playwright` 开发依赖，但没有浏览器测试配置和测试运行入口。交付工作流 `.github/workflows/verify.yml` 的 `verification` 汇总当前只依赖 backend、frontend 两个 job。

API 与 Worker 都使用真实 LiteLLM 客户端。需求解析返回 `RequirementParse`，行程生成经过工具调用、结果校验和数据库保存。API 注入 ARQ 队列，Worker 的 `generate_itinerary` 自行创建 planner 和仓储；仅覆盖 FastAPI 依赖不能替换 Worker 中的外部调用。

LLM 已支持配置 OpenAI 兼容端点，但 MCP 地址由 `mcp_bridge.py` 的 `_AMAP_MCP_URL` 固定构造。现有 pytest guard 只在 pytest 进程有效。应用及 Worker 加载 `.env`；Next 也可能加载个人环境文件，因此新的启动入口需要独立检查环境来源。

前端首次发送才创建会话；需求补充和确认通过对话输入完成，没有独立确认按钮。异步结果通过带 Cookie 的 EventSource 接收状态与进度，再获取持久化行程。已有页面展示每日行程和图片位，本次不要求添加交互地图组件。

## Goals / Non-Goals

**Goals:** 在隔离 Linux 环境中，以生产构建的前端和真实 API/Worker/数据库/队列验证成功主路径；通过确定性模型与地图响应保持稳定且无付费调用；验证一个失败终态；为本地与 CI 提供同一入口和诊断。

**Non-Goals:** 本次测试环境不是生产部署方案，也不证明真实模型质量或真实供应商连通性；生产 HTTPS、访问控制和负载容量需要各自验收。首版不扩展到多浏览器、移动端、连续微调、完整重试矩阵或真实模型评测。

## Approaches

| 方案 | 成本与覆盖 | 取舍 |
|---|---|---|
| 浏览器拦截业务 API 并返回固定结果 | 最快，但跳过真实 API、队列、Worker 和保存 | 适合组件和页面交互测试，不能满足本次主路径验收 |
| API/Worker 启动器注入内存 fake extractor/planner | 较轻，覆盖队列与保存，但跳过模型解析、工具协议和生成校验 | 适合业务集成测试；不作为主路径实现 |
| 本地 OpenAI 兼容服务与 MCP 服务 | 需要维护少量协议响应，保留真实客户端、解析与工具循环 | **推荐**，在端到端覆盖范围与维护成本之间取得平衡 |

## Decisions

### 1. 真实进程与生产构建

使用 Playwright Test 与 Chromium，首版串行执行、一个 worker、默认零自动重试，避免重试掩盖不稳定。新增 `@playwright/test`，与锁文件内 `playwright` 的实际版本保持一致，Chromium 由对应 Playwright 版本安装。

运行关系：Chromium → `next start` → FastAPI；API → PostgreSQL/Redis；独立 ARQ Worker → PostgreSQL/Redis 与本地 LLM/MCP。不 mock 业务 HTTP 路由、EventSource、仓储或队列，不直接写入生成结果。

前端先 `npm run build`，再 `npm run start`。构建时显式设置 `NEXT_PUBLIC_API_URL`，运行时沿用相同值。首版用 loopback HTTP，前端和 API 使用同一 hostname、不同端口；`COOKIE_SECURE=false` 仅用于此测试环境，CORS 精确允许测试前端 origin。这里验证 Cookie 与跨端口请求，不声称验证生产 HTTPS。

新增 `make verify-e2e` 调用统一编排脚本。脚本准备专用 PostgreSQL 16、Redis 7 容器，使用每次运行唯一的资源名称、随机宿主端口及临时卷；只向 loopback 映射端口。依赖安装和浏览器安装作为文档中显式准备步骤，运行入口执行构建、空库迁移、启动、测试和清理。

服务启动有健康检查及截止时间：等待数据库/Redis、本地假服务、API 和前端 HTTP 就绪。Worker 就绪不仅检查 PID，还需检查 ARQ heartbeat；测试开始前确认所有进程仍存活。启动失败立即退出，不能复用端口上已有的开发服务。迁移复用 `scripts/verify-migrations.sh`，不执行 pytest 的建表夹具。

### 2. 仅测试入口接入本地协议替身

把启动器、假服务与场景夹具放在 `backend/tests/browser_support/`，浏览器用例放在 `frontend/e2e/`。API/Worker 使用测试专用 Python 启动入口，复用现有应用工厂、WorkerSettings 和任务函数。

测试入口在导入应用前建立显式非敏感环境，并安装出站防护。LLM 指向本地 OpenAI 兼容服务；MCP 仅在测试进程中把模块地址常量替换为本地 MCP 地址，使用非敏感测试 key 启用真实桥接逻辑。正常应用入口不导入测试支持模块，不增加生产 fake 开关、测试 HTTP 路由或供应商端点配置。

假 LLM 通过请求内容和响应契约识别需求抽取、工具请求和行程响应，不依赖全局“第几次调用”。固定场景包含：缺少日期的规划请求、补充日期、对话确认、一次 `maps_text_search` 调用及符合当前 `TripPlan` 校验的两日行程。使用固定未来日期（例如 2099-05-01 至 2099-05-02），避免随执行日期过期。未知请求或不满足预期契约的请求应记录并导致本轮验证失败，不返回万能成功响应。

假 MCP 使用项目已有 MCP SDK 提供 Streamable HTTP 服务，覆盖 initialize、list_tools、call_tool；仅提供场景需要的工具 schema 和固定 POI 坐标/文本。服务记录接收的调用，最终断言 Worker 完成过工具调用，防止“地图静默降级、纯模型成功”被误判为 MCP 验证通过。

首版不返回外部图片 URL，验证图片占位；假 POI 中的关键地点名称必须在固定行程和浏览器断言中对应。假服务只负责返回外部响应，不负责推进业务状态、发布完成事件或保存 Trip。

### 3. 跨进程防护与数据隔离

测试运行只接受自建临时资源的连接信息；不得接受任意开发/生产数据库目标。脚本拒绝根目录、backend、frontend 中会被加载的私有 `.env` 文件（允许 `.env.example`），提示在干净 checkout 运行，不修改或删除已有文件。子进程环境采用明确允许清单，移除真实供应商、邮件及观测配置，LiteLLM 使用本地价格表，观测导出关闭。

API、Worker、假服务及数据准备进程在应用导入前安装测试网络 guard：只允许已分配的 loopback 服务地址/端口，阻止其他解析和连接，包括 IPv4/IPv6 连接路径。记录被阻止的尝试到运行专用诊断文件；即使调用方捕获异常并降级，编排器仍以非零退出结束。防护要有不发送真实请求的回归证明：遗漏 LLM 地址、恢复高德地址、异常被捕获、允许的本地数据库/假服务正常可达。

浏览器侧对应用页面请求采用精确 origin 允许清单；已有 Google Fonts 样式请求使用本地空样式夹具并采用系统回退字体，其余外部请求在发送前阻止并记为失败。不拦截或伪造正常业务响应，也不对字体外观作验收。安装包和浏览器下载发生在测试启动前，不属于业务出站窗口。这些防护覆盖本次应用链路，不宣称提供整个 runner 的通用网络沙箱。

使用测试准备脚本调用现有账号创建逻辑，在专用数据库建立非敏感账号；浏览器必须通过实际登录界面登录，不直接注入 Cookie。每个场景使用不同账号和浏览器上下文，Redis/数据库仅本轮共用，串行运行，不执行全库清理命令。准备与检查脚本只有测试资源权限。

### 4. 成功主路径与失败场景

**成功主路径：**

1. 未登录访问应用，经登录页使用预置账号登录。
2. 在新对话输入“想去厦门玩两天，两人同行，喜欢文化”，首次发送创建会话并进入对应会话 URL；观察日期澄清。同行和兴趣来自输入，补充日期后才能观察到需求摘要而非继续询问可选信息。
3. 补充固定日期，观察需求摘要；发送“没问题，开始安排吧”确认。
4. 观察生成态和至少一个真实服务端进度阶段，保持在同一会话；工具阶段假服务通过有界 gate 暂停，测试看到进度后释放，避免生成过快漏掉中间态。gate 最长 30 秒，超时算失败，不用固定 sleep 同步。
5. Worker 调用假 MCP、完成校验并保存；观察“已生成”和两日内容，核对代表性地点与日期。
6. 刷新页面，再经侧栏重新进入会话，并打开“查看行程”；结果一致、输入不再处于生成等待态、未再次触发生成。
7. 通过测试检查脚本确认该账号的会话、消息与 Trip/day/item 已保存；结合假服务调用记录确认生成由真实 Worker 执行，恢复页面没有额外生成调用。

**生成失败：** 独立账号完成相同确认流程，假 LLM 在 Worker 的生成阶段返回稳定的错误响应（覆盖客户端可能发生的有限重试）。观察服务端失败终态、对话内失败消息、生成卡片消失和输入恢复；刷新后失败消息仍存在。这里只验证现有失败回流，不新增重试功能。

优先用 role、label、可见文字和 URL 定位，等待响应、状态或断言条件，不使用任意 sleep。仅在必要位置补充稳定的可访问名称或 `data-testid`，不改变页面布局和业务行为。若发现真实链路缺陷，先记录阻塞及最小修复方案；不能以扩大 mock 边界或跳过断言解决，大范围整改另行确认。

### 5. CI、诊断与运行成本

在现有工作流增加独立 `browser-e2e` job，沿用 Ubuntu 24.04、Python 3.14 / 仓库 Python 版本文件、uv 0.9.30、Node 24.12.0 和冻结安装。与已有 backend/frontend job 并行运行，独立构建前端，不通过跨 job 共享 `.next` 引入额外耦合。安装 Chromium 及系统依赖，使用 runner Docker 启动专用数据服务；无需 secrets。

`verification` 的 needs 增加 browser-e2e，显式检查三个结果全部为 success；失败、超时、取消和跳过均不能显示通过。push、PR、workflow_dispatch 使用相同门槛，保留现有 ref/PR 取消策略和只读权限。

E2E job 上限 20 分钟；单用例上限 120 秒，单断言上限 15 秒，启动等待最多 90 秒。首轮记录安装、构建、启动和用例各阶段耗时，不将预算视为已测量性能。缓存仅优化依赖下载，按锁文件和浏览器版本区分；不以减少验证范围或增加自动重试换取绿色结果。

生成 HTML/JUnit 报告，失败保留 trace、截图及视频；保留 API、Worker、假服务、容器日志和调用/防护记录，记录 Git SHA 及工具版本。上传已产生的诊断使用 `if: always()`，保留七天，排除环境文件、数据库快照和敏感配置。取消时只保证可用的已产生诊断，不保证硬终止后仍有完整产物。

编排器在成功、失败和可捕获信号下先采集日志，再结束自己启动的子进程和删除自己的容器/临时卷；不得停止现有开发服务或运行广泛 `docker compose down -v`。异常中断的运行使用唯一资源标识提供显式残留清理方法，保留测试报告。

## Expected Files

- Create: `frontend/playwright.config.ts`、`frontend/e2e/main-flow.spec.ts` — 浏览器配置及成功/失败用例。
- Create: `backend/tests/browser_support/` — 测试 API/Worker 启动器、网络防护、本地协议假服务、固定场景、账号准备和持久化检查。
- Create: `backend/tests/unit/test_browser_e2e_support.py` — 防护、场景匹配及测试启动边界回归。
- Create: `scripts/verify-browser-e2e.sh` — 资源准备、迁移、进程编排、报告及清理。
- Modify: `frontend/package.json`、`frontend/package-lock.json` — Playwright Test 依赖及运行入口。
- Modify: `frontend/vitest.config.ts` 及备用 Vitest 配置（若现有发现规则会收集 `e2e/`）— 排除浏览器用例，保持原有单元测试集合。
- Modify: `frontend/eslint.config.mjs` — 排除生成的浏览器诊断目录，避免 lint 检查报告自带的打包脚本。
- Modify: `Makefile`、`.github/workflows/verify.yml`、对应 `.gitignore`、`README.md` — 本地入口、CI 门槛、产物与操作说明。
- 必要时只在所测组件补充稳定的可访问名称或测试定位属性；不预先重构现有应用。

## Acceptance

1. 无个人环境文件与真实密钥的干净 Linux 环境中，按文档运行成功与失败场景；记录实际耗时。
2. 成功场景连续三次通过（不同运行资源），每次执行真实队列/Worker、工具调用、保存及恢复；零自动重试。
3. 故意破坏 MCP 替身配置或吞掉被 guard 阻止的异常时验证失败；正常场景没有未允许外部调用。
4. 受控浏览器断言失败、Worker 未就绪及取消场景使整体验证不通过，已有报告可查看，自己创建的资源可清理。
5. 现有后端/前端验证继续通过；实际 GitHub push/PR/手动运行需在用户授权提交和推送后取得记录，本地通过不能替代托管验收。

## Risks / Trade-offs

- 假协议响应需要随 `RequirementParse`、`TripPlan` 和 MCP 工具契约同步更新；严格匹配避免静默漏测，但可能暴露应当修正的夹具漂移。
- 跨进程启动、SSE 和浏览器等待增加耗时与排障面；首版串行、小场景、显式就绪检查降低维护量。
- 私有 `.env` 检查意味着日常开发 checkout 可能需要另建干净验证 checkout；宁可明确提示，也不让真实凭据混入测试。
- 该验证覆盖本地 HTTP 和假供应商协议，不替代生产 TLS、实际模型/MCP 连通性和容量测试。
