# browser-e2e-main-flow — 验证记录

## 状态与代码范围

2026-10-12 完成本地及 GitHub 托管验收。实施按用户授权拆为 `99a8540`（change 文档）、`eb0dffe`（隔离服务及编排）、`9fc2edc`（浏览器与 CI 集成）并推送。下列本地结果来自基于 `91070fe063f0bc6a41534c4c82769eaebe53deb9` 的实施工作区，托管运行验证的是实施后的代码版本。

新增 Chromium 浏览器用例、本地 LLM/MCP 协议假服务、测试启动器和出站防护、统一编排入口及 CI job。正常生产入口和业务逻辑未修改。正式 spec 随本次归档同步。

任务 4.3 已通过实际 push、PR、手动运行、受控失败与恢复、取消及报告下载验收，完整记录见下文。

## 测试与构建

| 检查 | 实际结果 |
|---|---|
| 原有后端基线 | 346 passed，97 个既有 HTTPX Cookie 弃用警告 |
| 最终完整后端测试 | 干净 Linux 环境 399 passed，97 个既有警告，63.93 秒 |
| 前端默认 Vitest | 21 个文件、144 个测试通过，未缩减原有集合 |
| ESLint | 0 errors / 9 个既有 warnings；生成的测试报告目录已排除 |
| 前端生产构建 | 干净 Linux 环境通过，包含 TypeScript 检查与页面生成 |
| 新增 Python 支持代码 | Ruff / BasedPyright 定向检查通过 |
| CI / 文档 | actionlint、Shell 语法、`git diff --check` 通过；OpenSpec valid，仅项目允许的中文 SHALL/MUST 警告 |

后端新增 53 个回归：协议场景 25、防护与环境隔离 19、编排边界 9。协议测试包含真实 loopback MCP SDK initialize / list / call；防护测试包含 IPv4 / IPv6、DNS、异常捕获、真实 TCP 与 Python 3.14 `sendmsg`，编排测试包含进程消失时继续清理。关键缺陷均先取得失败回归，再修正并验证通过。

## 浏览器验证

两个用例均通过：

1. 登录 → 首次发送创建会话 → 日期澄清与补充 → 对话确认 → 真实进度 → 真实 Worker 调用假 MCP 并保存两日行程 → 刷新 → 侧栏重新进入 → 只读行程；数据库归属和保存内容检查通过，恢复未增加生成调用。
2. Worker 生成阶段受控失败 → 服务端失败终态 → 页面失败消息与输入恢复 → 刷新后失败消息仍存在；数据库保持 PLANNING 且无生成日程。

| 环境 / 运行标识 | 结果 | 构建 / 浏览器耗时 |
|---|---|---|
| 干净 Linux `ad68ac4db4a2` | 2 passed | 10.41 / 7.55 秒 |
| 干净 Linux `c2e4842d9c2d` | 2 passed | 4.70 / 7.29 秒 |
| 干净 Linux `0b55814f4345` | 2 passed | 3.79 / 7.54 秒 |
| 最终统一入口 `3948f7b48dc4` | 2 passed、自动清理通过 | 4.32 / 8.93 秒 |

Linux 验证为 Debian 12 / aarch64，Python 3.14.3、uv 0.9.30、Node 24.12.0、npm 11.6.2；源码副本不含本机依赖和私有环境文件，使用 `uv sync --locked --extra dev`、`npm ci` 和匹配版本 Chromium 安装。三轮使用不同空数据库和 Redis，串行、零自动重试。

自动审批拒绝把宿主机 Docker socket 挂载进 Linux 容器，因此 Linux 验证由宿主机准备和清理数据容器，Linux 容器执行迁移、构建、应用、Worker 和浏览器；没有挂载 socket。统一 `make verify-e2e` 编排入口在 macOS 上实际验证。随后 GitHub Ubuntu 24.04 / x86_64 上的统一入口也已实际通过；本地结果与托管结果分别记录，不相互替代。

## 负向验收与审查

| 场景 | 观察到的结果 |
|---|---|
| Linux `31ef521d851a`：临时副本把两日断言改为 99 日 | 非零退出；保存 JUnit、HTML、trace、截图和视频；正常工作区未改动 |
| Linux `c81816292247`：临时副本遗漏 MCP 地址替换 | 非零退出；guard 在 DNS 解析前阻止 443 端口调用；业务捕获/降级仍留下违规记录，最终检查失败 |
| Linux `a9d85eab36d1`：Worker 启动失败 | 就绪检查检测到进程退出，未执行浏览器；保留 Worker 日志并清理本轮数据容器 |
| 统一入口 `ff8809f770a9`：浏览器启动时发送 SIGTERM | 返回 143，保留已有服务日志与假服务记录，本轮两个容器均已移除 |
| CI 汇总脚本 | 检查三项 success/failure/cancelled/skipped 的 64 种组合，只有全 success 返回成功 |

两轮独立只读审查发现并修正：MCP SDK 拒绝的协议错误漏记，以及进程在 poll 与 signal 之间退出时清理提前中断。对应回归和定向复审通过，无剩余阻塞发现。

所有临时变异仅发生在独立 Linux 验证副本；未修改业务接口响应、队列或生成结果来满足浏览器断言。现有外部字体样式使用空 CSS 夹具，采用系统回退字体，不验证字体外观。

## 诊断与运行边界

上述诊断已保留在忽略目录 `frontend/test-results/browser-e2e/<run-id>/`，不会提交。真实 LLM/MCP 凭据未注入，本轮模型和工具响应全部来自本地假服务。

本机直接构建曾遇到受限端口错误；未切换构建工具或降低门槛，干净 Linux 生产构建及统一 E2E 入口中的生产构建均通过。ESLint 最初误收集报告附带的打包脚本，已将生成目录排除。

发现一个非阻塞的既有问题：收到第一条进度前，未带时区的 `created_at` 在 Asia/Shanghai 浏览器中可能短暂显示约 8 小时等待；真实进度到达后等待时间恢复。后续可独立统一 API 时间戳的 UTC 时区契约，并补充首次进度到达前的时间显示回归；本次没有扩大业务改动范围。

生产 TLS、真实供应商连通性和容量测试仍应在对应部署验收中验证。全部 16 项任务验收完成，change 随本次提交归档。


## GitHub 托管验收

| 入口 / 场景 | 运行 | 结果 |
|---|---|---|
| main 手动运行 | [38227000656](https://github.com/gyh9457/Tripilot/actions/runs/38227000656) | backend / frontend / browser-e2e / verification 全部成功 |
| 同 ref 并发取消旧 push | [38226969004](https://github.com/gyh9457/Tripilot/actions/runs/38226969004) | 三个检查取消，verification 失败，整体 cancelled |
| 临时分支受控失败 push | [38227072946](https://github.com/gyh9457/Tripilot/actions/runs/38227072946) | backend / frontend 成功，browser-e2e / verification 失败 |
| 草稿 PR 受控失败 | [38227317252](https://github.com/gyh9457/Tripilot/actions/runs/38227317252) | 同上；只有故意破坏的浏览器断言失败 |
| 恢复后的 push | [38227886675](https://github.com/gyh9457/Tripilot/actions/runs/38227886675) | 全部成功 |
| 恢复后的 PR | [38227891274](https://github.com/gyh9457/Tripilot/actions/runs/38227891274) | 全部成功 |

手动成功运行基于 `9fc2edc`。失败分支提交 `da560ae` 把两日断言临时改为 99 日；`be94233` 恢复断言。临时草稿 [PR #2](https://github.com/gyh9457/Tripilot/pull/2) 不合并；关闭并移除远端验收分支，main 不包含测试变异提交。

成功、失败及恢复的三个报告均实际下载并解析：后端 399、前端 144、浏览器 2 个用例。成功/恢复均零 failure、error、skip；受控失败只有浏览器 1 failure，其余用例通过。失败报告中的 trace、截图和视频均可查看，API/Worker/假服务日志同时保留。下载保存在忽略目录 `.mine/ci-e2e-acceptance/`。

Artifacts API 确认成功与失败的报告 `expired=false`，`expires_at` 为上传后七天。例如手动浏览器报告上传于 `2026-10-12T09:03:08Z`，到期于 `2026-10-19T09:03:07Z`。报告中没有出站违规，假服务 violations 为空；受控失败确由断言产生。

托管手动运行的空库迁移 1.82 秒、账号准备 0.92 秒、前端构建 16.17 秒、两个浏览器用例 10.13 秒。CI 总时长还包括依赖与浏览器安装、资源启动、上传和缓存，不能用用例耗时代替完整运行耗时。
