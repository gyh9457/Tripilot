# delivery-verification-baseline — Tasks

实施依据：[design.md](design.md) 与 [delivery-verification spec](specs/delivery-verification/spec.md)。所有任务使用 Python 3.14、Node.js 24.12.0 及冻结依赖安装；默认验证不使用真实服务凭据。任务完成后记录实际命令与结果，提交前等待用户同意。

## 1. 核实并建立本地验证入口

- [x] 1.1 用 `uv sync --locked --extra dev` 与 `npm ci` 安装两端依赖；在专用 PostgreSQL 16 测试库上运行完整 `uv run --locked --extra dev pytest`，前端运行 `npm test`、`npm run lint`、`npm run build`，记录各自通过/失败和耗时。
- [x] 1.2 对 1.1 的具体失败定位原因，修复必需检查暴露的最小问题并运行对应回归；若需要大范围整改，先报告失败清单与影响。不得跳过用例、忽略退出码或自动切换备用 Vitest 配置。
- [x] 1.3 在 `Makefile` 增加 `verify-backend`、`verify-frontend` 和 `verify`，复用设计中的现有命令；验证失败能向上返回非零退出，且不创建 `.env`、证书或自动启动开发观测服务。

## 2. 默认测试外部调用防护

- [x] 2.1 在 `backend/tests/conftest.py` 定义导入应用前的非敏感测试环境，设置本地模型 endpoint、测试 key、空 AMAP key、关闭默认观测导出和本地 LiteLLM 价格表；保留现有 `DATABASE_URL_TEST` 的显式测试库选择。
- [x] 2.2 先在 `backend/tests/unit/test_external_call_guard.py` 写用例：遗漏模型 fake 会失败、遗漏 MCP transport fake 会失败、异常被业务捕获仍失败、显式 fake 能通过；使用隔离的子 pytest 运行验证失败结果，不发送实际网络请求。确认这些断言在防护加入前不能成立。
- [x] 2.3 实现 function-scoped autouse guard，阻止 `client.acompletion` 与 `mcp_bridge.streamable_http_client`，记录尝试并在 teardown 检查；复用现有 monkeypatch 方式，不改应用运行时依赖选择。
- [x] 2.4 运行防护回归和完整后端 pytest，确认已有模型/MCP、Eval、HTTP 流程和数据库用例全部可用；核对报告不包含真实 key 或私有环境内容。

## 3. 独立空库迁移验证

- [x] 3.1 增加 `scripts/verify-migrations.sh`，要求显式 `MIGRATION_DATABASE_URL`，使用冻结 Alembic 命令升级，并以 Alembic API 比较数据库实际 heads 与仓库 heads；缺配置时退出，不使用开发连接默认值，不创建或删除数据库。
- [x] 3.2 在独立的 `tripilot_migration_check` 空库运行脚本，确认升级成功；用缺少 URL 和实际版本不符的受控场景确认非零退出，核对测试库仍独立。完成后显式清理验证库。

## 4. GitHub Actions 工作流与失败诊断

- [x] 4.1 创建 `.github/workflows/verify.yml`，提供 push、pull_request、workflow_dispatch；设置只读权限、PR/ref 并发取消、固定 runner/运行版本及 15 分钟 job 上限，所用 actions 固定 SHA，uv 固定到兼容版本，记录实际工具版本与 Git SHA。
- [x] 4.2 后端 job 使用带 healthcheck 的 PostgreSQL 16 service；由容器内 psql 创建独立迁移库，先运行迁移脚本，再运行完整 pytest。前端 job 运行冻结安装、默认 Vitest、lint 和生产构建；真实 Redis/Worker 不作为现有测试的启动依赖。
- [x] 4.3 配置两端 JUnit 报告、失败时上传和七天保留期，补齐报告目录忽略规则；添加 `verification` 汇总 job，只有后端与前端 job 均成功时才通过。
- [ ] 4.4 校验工作流结构、shell 脚本和本地对应命令。托管仓库接入后验证 push/PR 自动运行及手动触发，保留一次成功、一次受控失败的结果链接；确认失败/取消不被汇总为成功，已有报告仍能查看。未接入托管仓库时如实报告该验收未完成，不擅自推送或配置保护规则。

## 5. 文档与最终复查

- [x] 5.1 更新 README 的 Python/Node 要求、冻结安装、专用测试库及独立迁移库准备、`make verify`、报告和排障步骤；明确 HTTP e2e 与浏览器/真实 Worker 验证的边界。
- [x] 5.2 按 README 在干净环境复查验证入口，核对 CI 与本地命令一致；运行本 change 的 OpenSpec 校验及 `git diff --check`，检查 diff 仅覆盖基线需要的文件。
- [x] 5.3 向用户报告全部实际检查结果、托管运行链接及尚未完成的验收；未经用户同意不得 commit。

## 实际验收记录

本地及独立 Linux 容器验证已完成，详见 [verification.md](verification.md)。后端 335 个测试通过，前端 144 个测试通过、lint 为 0 errors / 9 warnings、生产构建通过；临时验证容器、数据库及网络已清理。

4.4 的工作流静态检查、shell 检查、本地对应命令与受控失败均已验证；由于当前没有 Git remote，托管 push/PR/手动触发及 artifact 下载验收仍未完成，因此保留该项未勾选，暂不归档 change。未执行 commit 或 push。
