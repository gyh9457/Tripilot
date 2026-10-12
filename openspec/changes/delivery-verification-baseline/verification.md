# delivery-verification-baseline — 实施与验证记录

日期：2026-10-12。改动尚未提交，验证对象为本工作树；基准 HEAD 为 `328cb69458bc07cc3e1742c8d0dc40b1efe40710`。

## 已实现

- GitHub Actions 分别验证后端与前端，固定工具版本、只读权限、取消旧运行、超时和七天 JUnit 报告；汇总检查要求两个 job 都成功。
- `make verify`、`verify-backend`、`verify-frontend` 复用现有测试/lint/build，并传播非零退出状态。
- 显式目标数据库上的迁移升级与 Alembic heads 核对，迁移库独立于测试清表库。
- pytest 导入前的非敏感配置及模型/MCP 外部调用 guard。guard 在出站前阻止调用，并在 teardown 报告被业务捕获的意外调用。
- README 记录版本、锁文件安装、独立数据库、命令、报告和覆盖边界。

## 基线暴露的问题及针对性修正

初始后端 331 个测试通过；初始前端 137 个测试通过，但 lint 有 37 个错误，分布在六个文件。用户已同意在本 change 内修复这些阻塞。

- 会话用于渲染的当前 ID 和上一版行程快照改由 state 保存；生成中会话的初始订阅由 state 初值建立。由 key 重建的会话无需在 effect 中同步清空错误。
- 对话 adapter 在实际发送消息时创建，避免渲染阶段把访问 ref 的回调传入工厂；共享 pending turn 保留重试 message ID。
- Markdown 自定义组件保留浅比较和实例稳定性，使用受条件保护的 state 更新代替渲染阶段读写 ref。
- 推理面板用 state 保存初始默认展开状态；图片弹窗只在用户打开后创建 portal。
- 附件 object URL 由外部订阅管理创建与释放，避免 effect 同步 setState，并验证移除及重新添加同一文件。
- Linux 生产构建发现 jsdom 缺失类型声明及三个测试样本日期不符合类型：添加固定版本 `@types/jsdom` 并同步锁文件，修正测试样本日期。新增测试组件的消息配置也经过构建期类型核对。

新增前端回归覆盖微调高亮、Markdown 自定义组件状态、MIME 图标、弹窗焦点与滚动恢复、推理面板和附件清理；保留已有首次创建、重试、续订和进度更新不重建消息节点的测试。

## 验证方式与结果

本机为 macOS ARM64。额外使用无 `.env`、证书、宿主依赖目录或生产数据的 Linux ARM64 容器安装并执行检查：Python 3.14.3、uv 0.9.30、Node.js 24.12.0、PostgreSQL 16。容器基于 Debian Bookworm；它验证 Linux 兼容性，不替代计划中的 Ubuntu 24.04 x86_64 GitHub runner 结果。所有数据库均属于本次专用临时容器。验证后已清理本次三个容器及网络；JUnit 报告保留于被 Git 忽略的 `backend/test-results/` 和 `frontend/test-results/`。

| 检查 | 结果 |
|------|------|
| Linux `uv sync --locked --extra dev` / `npm ci` | 成功，锁文件未被验证命令修改 |
| Linux `make verify-backend PYTEST_ARGS="-q --junitxml=test-results/pytest.xml"` | 335 passed，59.88 秒；包含四个 guard 子 pytest 回归 |
| 前端全部 Vitest | 144 passed，21 个文件；最终 Linux Make 入口运行耗时 5.08 秒 |
| 前端 ESLint | 0 errors、9 个已有非阻塞 warnings；未关闭规则或排除源文件 |
| Linux `next build` | 完整生产构建通过；新增类型修正后再次经完整 Make 入口验证 |
| 空库迁移 | 执行全部迁移并核对 head `a7b8c9d0e1f2` |
| 缺少迁移 URL | 退出码 2，在执行迁移前拒绝运行 |
| 受控迁移版本不匹配 | 在临时库中将版本改为旧 head，脚本非零退出并报告实际/预期 head；随后恢复临时库 |
| guard 的红绿验证 | 实现前 3 failed、1 passed；实现后 4 passed，tripwire 保证失败验证也不发真实请求 |
| Make 失败传播 | 受控失败证明返回非零，前端 lint 失败不会继续 build |
| CI 汇总脚本 | 两个 success 通过；failure、cancelled、skipped 均失败 |
| actionlint 1.7.12 / shell 语法 / 修改的 Python lint | 通过 |
| OpenSpec 校验 / `git diff --check` | 通过；OpenSpec 中文 SHALL/MUST 提示保留可见 |
| 独立只读代码审查 | 未发现需要修改的问题 |

默认测试没有真实模型、高德或邮件调用。现有 HTTPX Cookie 弃用提示、部分 React 测试 act 提示及 lint warnings 保留可见。`npm ci` 的依赖审计报告 21 项（4 moderate、15 high、2 critical），本 change 未通过自动升级依赖处理审计项；公网安全验收需继续评估具体依赖及可达路径。

## 尚需托管环境验收

当前仓库没有 Git remote，且未获得 commit/push 授权。GitHub 的 push/PR/手动触发、实际 workflow 汇总结果及 artifact 上传/下载仍待仓库接入后验收；本地脚本及 Linux 容器结果不能替代这些记录。`tasks.md` 保留该步骤未完成，暂不归档 change。

## 上传前的安全修正（2026-10-12）

用户授权处理敏感信息审计发现，并选择在独立副本中脱敏历史。

- 当前文件中的五处个人电脑路径已替换为通用路径；根目录与后端忽略 `.env` / `.env.*`，保留 `.env.example` 模板。
- JWT 不再回退到开发默认密钥；缺失、空白或两个已知占位值会在认证服务初始化时被拒绝。示例配置留空，README 和 worktree 提示要求填写随机密钥。
- 新增无效配置回归先得到 9 failed / 11 passed，修复后认证基础设施 20 passed。完整 `make verify-backend` 在专用临时 PostgreSQL 16 库上运行，346 passed / 97 个既有警告，59.71 秒；临时数据库容器已清理。JWT 文件与原测试文件仍有 4 条既有 Ruff 提示，规则与数量已对照 HEAD 核对，本次未新增。
- 独立发布副本位于被忽略的 `.mine/github-publication`，分支 `codex/publication`。git-filter-repo 2.47.0 清理历史路径，并将作者、提交者姓名及邮箱匿名化；所有原命名分支的提交日期和 subject 顺序保持一致，当前 HEAD 保留 239 个提交。原仓库 HEAD 和全部 refs 经核对未变化。
- 当前待交付文件同步至副本，仍为未提交改动；副本没有 remote。后续上传应从该副本执行，原仓库保留原始历史。旧/新 commit SHA 的映射保存在副本 `docs/publication/commit-map.txt`，可据此查找 Eval 报告引用的旧版本。
- 最终 Gitleaks 8.30.1 对发布副本当前文件及全部可达历史扫描均为零告警；补充逐对象核对未发现个人路径或原作者邮箱。独立只读审查未发现阻塞问题。

GitHub 托管验收仍待仓库接入及提交/推送授权。
