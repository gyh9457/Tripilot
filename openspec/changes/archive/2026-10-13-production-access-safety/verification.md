# production-access-safety — 验证记录

## 实施范围

2026-10-13 用户确认开始实施。沿用 change 已评审设计：用户每日 1,000 次、全局每日 5,000 次实际模型请求，UTC 日界线，不设置应用层单次输出 Token 或金额上限。其余配置采用 design 中的默认值。密码重置仅隐藏登录页入口，直接页面及后端业务保持可用。未经用户同意不得提交、推送或归档。

## 改动前基线

当前已管理的独立 worktree、detached HEAD `e3a4b9d`；已有登录页入口隐藏改动保留。Docker 原先未启动，启动既有 OrbStack 后新建无开发数据卷的专用 PostgreSQL 16 / Redis 7 测试容器。

| 检查 | 命令 / 环境 | 结果 |
|---|---|---|
| 后端完整测试 | `DATABASE_URL_TEST=…:55439/tripilot_test backend/.venv/bin/python -m pytest -q`（backend 内） | 399 passed / 97 个既有警告，62.21 秒 |
| 前端完整测试 | Node 24.12.0，`npm test -- --reporter=dot` | 21 文件、144 测试通过，5.03 秒 |
| 前端 lint | `npm run lint` | 0 errors / 9 个既有 warnings |
| 构建与浏览器 | Node 24.12.0，`make verify-e2e`，run `194600827d72` | 生产构建 4.5 秒、浏览器 2 passed / 8.39 秒；迁移、准备账号及自动清理通过 |

本机沙箱内单独运行单元测试曾出现 3 个 loopback bind 权限失败；在允许本地网络的完整测试运行中通过，不作为业务缺陷。`uv` 默认用户缓存不可写，直接使用已有锁定环境 `.venv/bin/python` 运行基线。后续必要的依赖安装使用明确临时缓存，不改变验证门槛。

## 实施后验证

初次本地整体验证与独立复审已完成；该检查点尚未提交、推送或归档。后续归档收尾见本文末节。

### 分组实施证据

- 账号与会话：完整后端 413 passed；CLI 密码回显边界修复后 3 个回归通过；空库／既有用户迁移、并发吊销和权限矩阵通过，独立审查通过。
- 配置与请求边界：完整后端 472 passed / 121 个 Cookie 弃用警告，65.84 秒；随后仅新增两条正文测试，相关集合 99 passed。真实 Redis 8 个集成回归通过；写入限制与历史响应模型分离，保留旧数据读取。重试完整需求和嵌套 location 边界两项审查发现已修复，相关 66 个回归通过，定向类型检查与复审通过。
- 依赖：实际锁文件审计与原始公告可达性记录见 [dependency-audit.md](dependency-audit.md)，未确认当前 Linux 目标和代码路径下必须修复的运行可达高危漏洞，不执行强制全量升级。
- 静态检查：新增边界文件 Ruff 通过；完整 basedpyright 仍有 29 个既有测试类型错误，不宣称完整类型检查通过。CI YAML 通过 actionlint 1.7.7。

- 持久化额度与共同出站：完整后端 525 passed / 121 个既有 Cookie 弃用警告，71.34 秒；定向模型边界 24 个回归通过，真实额度 11 个、空库／升级迁移 2 个回归通过。锁定 SDK 的 complete/chat 两种调用、429/500 实际 HTTP 计数均验证，无隐式重试或输出 Token 上限。定向 Ruff／类型检查及独立审查通过。

- 前端：168 个测试、定向类型检查、lint 0 errors / 9 个既有 warnings；Cookie 写请求顺序竞态修复新增 4 个回归，相关 36 个测试通过，复审通过。直接 Turbopack 构建在用户 shell 环境曾遇端口权限错误，Webpack 构建仅作为诊断。控制代理沿用现有 E2E 的隔离环境执行默认 `npm run build` 已通过（没有切换正式构建命令）。该检查点之后的完整前端／浏览器组合结果见下表。

- 敏感诊断：完整后端 530 passed / 121 个既有警告，71.19 秒。422 根列表回显漏洞修复后，真实登录／重置回归及关联集合 64 passed；定向 Ruff／类型检查与独立复审通过。保护覆盖标准 Python logging 最终格式化、应用包装的 OTLP trace 属性／事件／状态描述与 422 敏感输入。代理、云端、前端或绕过该边界的自定义输出需在各自边界保护，见运行说明。

### 取消完整模型输入上限前的组合验收

| 检查 | 实际命令 / 环境 | 结果 |
|---|---|---|
| 完整后端 | backend 内 `DATABASE_URL_TEST=…:55439/tripilot_test REDIS_URL_TEST=redis://127.0.0.1:56379/15 .venv/bin/python -m pytest -q` | 535 passed / 121 个既有 Cookie 弃用警告，71.92 秒 |
| 空库与升级迁移 | 上述完整集成集合 `test_model_quota_migration.py`；E2E 新空库 `alembic upgrade head` | 2 个空库／旧库回归通过；最终 head `a9b0c1d2e3f4`，旧密码与 token_version 保留、账号启用 |
| 完整前端 | Node 24.12.0，frontend 内 `npm run test -- --run` | 26 文件、179 测试通过，5.44 秒；跨页面修复前 173 测试通过 |
| 前端 lint | 同环境 `npm run lint` | 0 errors / 9 个既有 warnings |
| 默认生产构建与真实浏览器 | 同环境 `make verify-e2e`，run `b7e600e13586` | Turbopack 构建 2.88 秒；7 passed，浏览器阶段 19.51 秒；临时资源清理通过 |
| 浏览器支持与取消回归 | runner / protocol / isolation / database session / stream session 定向 pytest | 57 passed / 2.91 秒；定向 basedpyright 0 errors |
| CI / 规格 / diff | actionlint 1.7.7；Node 24 OpenSpec CLI `validate production-access-safety --json`；`git diff --check` | 均通过；规格仅保留中文规范措辞触发的 SHALL/MUST 提示 |

最终浏览器包含原有成功／失败主路径和新增的注册／来源、用量／中途额度、跨页面退出及跨页面 Cookie 写顺序验收。测试真实 API、Worker、PostgreSQL、Redis，模型及 MCP 使用本地协议替身。全轮 15 次本地模型 HTTP、18 次本地 MCP POST，真实外部调用 0；无意外网络或协议违规。额度场景 3 次解析加 1 次 Worker 模型请求与个人计数一致；生成 gate 期间将测试账号实际计数调至上限，释放后下一次模型出站被拒绝，无第 5 次请求或自动重试。持久化一个失败消息，刷新后保留恢复时间与可用输入。

验收发现 SSE 断开时 AnyIO 取消可能中断数据库清理与鉴权复核，导致后续刷新会话 500。先用失败回归证明，再保护复核和清理完成；最终两轮浏览器均通过，API 日志无 500、InterfaceError 或连接终止异常。失败运行记录保留，不以浏览器重试掩盖。

本机证据位于 `frontend/test-results/browser-e2e/b7e600e13586/`：JUnit、HTML、日志、`quota-evidence.json`、`source-denial-evidence.json`、用量和失败恢复截图。目录为忽略的运行产物，需在托管 CI 中重新生成并上传报告；本次尚无托管运行记录。

独立复审另发现慢行程查询超过 15 秒时可与鉴权复核并发使用同一 AsyncSession。已用失败回归证明，改为通过依赖注入为每次复核创建独立短会话，保留订阅后读取行程的顺序；取消和慢查询 5 个回归、真实 HTTP 16 个回归及最终上述浏览器运行通过。

分组独立复审均通过，浏览器复审发现的并发会话问题已修复并经独立复审确认；整分支复审及其修复复审均已通过。用量菜单和中途拒绝截图已人工核对：文案可读、个人数字准确，恢复时间显示本地时区，失败后输入恢复。

整分支复审发现单页面 Cookie 写队列不能覆盖同源多页面的旧 refresh 响应。已增加 Web Locks 协调与不支持时明确拒绝的交互；双模块共享 Cookie jar 的回归先复现 6 个失败，再通过 15 个定向测试，完整前端 179 个测试通过。真实双页面 refresh 200／401 验收已通过：仅延迟未改动的实际 API 响应，新登录等待旧响应完成；最终 Cookie actor 与新账号、实际受保护资源的 user_id 一致，旧账号资源返回 404。新增场景模型／MCP 调用均为 0；完整 7 场景运行无意外网络、API 500 或连接异常。独立修复复审确认问题已解决，规格与质量均通过，无新增待修复项。

前端 `.env.example` 已从 `.gitignore` 的广泛规则中排除，样例只含公开 API URL 和关闭注册的构建配置；实际 `.env.local` 等秘密文件仍被忽略。最终 frontend 类型检查通过，测试 helper Ruff 通过。

## 收尾状态

本地实施与验收完成，tasks 1.1–5.5 全部完成。账号、请求边界、额度、前端、诊断、浏览器各组独立复审通过；最终整分支复审唯一跨页面 Cookie 发现也已修复并通过独立复审。专用 PostgreSQL／Redis 验证容器及临时卷已清理，浏览器 runner 的专用进程／容器亦已清理；开发服务未被停止。

当前改动保留在原 managed worktree，尚未提交、推送或归档。GitHub 托管 CI、目标 Linux 服务器的 HTTPS／代理／真实供应商连通与容量验收仍未执行；不得把本地结果表述为这些验收通过。用户授权归档后，再同步正式 auth Purpose 与登录入口契约，并将运行文档中的 change 审计链接改为归档路径。

## 2026-10-13 取消完整模型输入长度限制

按用户本地使用反馈取消应用层完整模型输入字节上限。删除 MODEL_INPUT_MAX_BYTES、Settings 字段、共同模型准入大小检查及新请求的 model_input_too_large 异常契约；上下文、工具 schema 与工具返回原样传入模型调用，没有新增截断或摘要策略。账号、配置、调用额度、120 秒超时和零 SDK 隐式重试继续执行。旧持久化错误消息仍兼容显示，模型供应商自身上下文窗口仍生效。

- 新增 complete/chat 长上下文回归先因旧限制失败，修改后通过；验证大段中文上下文、工具 schema/返回内容原样转发及一次额度消费。
- 后端单元集合：backend/.venv/bin/python -m pytest tests/unit -q，424 passed / 24.17 秒。
- 最后类型与风格调整后，模型和请求边界定向集合 69 passed / 2.72 秒。
- 修改范围 Ruff 通过，定向 basedpyright 0 errors；OpenSpec valid=true、diff 校验通过。
- 独立复审规格与质量均 PASS，无可执行发现；无真实供应商调用。

上述 535 后端、179 前端、7 浏览器组合结果属于本次调整之前的验收。输入限制调整的首次验证未重复完整数据库、浏览器或托管 CI 验收。运行中的 ARQ Worker 不自动热重载，重启 API 和 Worker 后再重试旧失败任务。尚未提交、推送或归档。

## 2026-10-13 归档与分类提交

用户确认本地自测正常，并授权归档、分类提交。OpenSpec 已归档为 2026-10-13-production-access-safety，同步 12 项新增与 1 项修改需求；补全正式规格 Purpose，正式登录场景命名为隐藏找回入口，并修正 README／运行说明的归档链接。

已启动的提交前验证全部通过：隔离 PostgreSQL／Redis 完整后端 535 passed / 121 个既有 Cookie 警告，80.09 秒；前端 26 文件／179 passed，7.94 秒；lint 0 errors／9 个既有 warnings。这轮完整后端已包含取消模型输入限制后的最终代码。验证未调用真实模型／MCP，未使用开发数据库；本次未重新运行浏览器或生产构建，已有证据见前文。

代码按后端能力、前端交互、浏览器验收、CI、文档与规格归档分成 5 个提交。真实 .env、密钥和运行产物不纳入提交。尚未推送；GitHub CI、目标 Linux 服务器部署、真实供应商与容量验收仍需后续执行。
