# 实施验证记录

## 环境与范围

本轮在隔离工作树 `/Users/guoyanhao/.codex/worktrees/6a57/Tripilot` 实施，基线 `dbf86bd503555dc13ba973cb3eec23bbe4c66819`。隔离验证发生在分类提交前，所用构建记录明确 `dirty=true` 和源码摘要；这是开发验证制品，正常生产部署入口拒绝它。提交后的干净版本仍需由 Linux CI 重新构建和验证。

宿主 macOS arm64，Docker 引擎为 OrbStack Linux arm64，Docker29.8.2/Compose5.5.0。显式构建 linux/arm64 和 linux/amd64；amd64 在本机涉及跨架构运行。本地证据是辅助验证，不替代 Ubuntu24.04/amd64 托管 CI 或真实服务器验收。

未读取或改写已有私有环境文件；测试使用临时独立 DB/Redis、合成凭据与本轮 CA。验证后按授权分类提交，尚未 push、归档或部署真实服务器。

## 已取得证据

- 前端既有 Vitest：26 files、179 tests通过。ESLint0错误，9条既有警告。
- 后端完整回归：专用新 PostgreSQL16.13/Redis7.4.8，安全迁移CLI与heads核对成功（a9b0c1d2e3f4），559 tests通过；未调用真实供应商。最后追加的后端单元回归为454 tests通过，新增内部DNS故障识别回归另外通过；未将不同运行的数量重复相加。
- 原有 `make verify-e2e`：run42de49a14832通过；迁移4.73s、seed1.96s、前端构建12.12s、浏览器19.69s，本轮资源已清理。这是既有test/HTTP回归，不作为生产HTTPS证据。
- 生产两端镜像：冻结安装与 standalone 构建成功，linux/arm64及linux/amd64均构建。运行时nonroot、后端Alembic/ARQ/Uvicorn可用、无pytest/测试目录/.env，前端含server.js与static资源。
- 真实负向构建：临时后端pyproject与uv.lock不一致，uv --locked拒绝更新；临时前端package.json与lock不一致，npm ci拒绝；锁文件均未改写。
- 操作入口行为回归：版本/平台/迁移heads核对、每轮fresh迁移、失败维护、TLS信任/主机名/正文/重定向、锁及超时容器清理有回归；20 tests通过，含可信本地TLS与失败处理。
- Caddy2.11.2固定镜像：firstboot维护、业务reload、普通restart/recreate后恢复active、失败维护状态持久化均在独立临时资源验证。
- 隔离验证可行性：NET_ADMIN namespace nft OUTPUT拒绝保留地址连接，业务捕获失败仍计数1；正常后端production入口经严格测试CA调用固定mcp.amap.com的真实SDK初始化/工具列表及HTTPS LiteLLM解析成功；严格协议violations空，业务阶段无意外出站。
- OpenSpec：change valid=true，无ERROR；中文需求的SHALL/MUST英文lint警告按项目约定忽略。

## 完整隔离生产 HTTPS 验证

`backend/.venv/bin/python scripts/verify-deployment.py --manifest /private/tmp/tripilot-deployment-final2-arm64/release.json` 退出码0，run `3473f34bb08f` 为 passed。根据报告目录与汇总的时间约179秒（阶段耗时保存在timings.jsonl）。[汇总报告](../../../test-results/deployment/3473f34bb08f/summary.json) 和同目录诊断为本地生成证据，Git忽略这些报告；托管CI将单独上传自己的报告。

使用正常production镜像与API/Worker入口：12项不安全配置启动拒绝、空库与旧schema迁移/heads、登录与安全Cookie/受保护接口/来源拒绝/关闭注册、refresh/logout、真实队列与Worker规划及失败终态、35秒SSE空闲与3次断开/重连、API事务和Redis订阅释放、真实客户端身份及伪造转发头拒绝、内部服务无宿主发布端口、依赖故障与恢复、重建后账号/会话/行程/额度/Redis标记保留、代理单独重启均通过。重建后读取保存结果不重复生成。

API、Worker、前端、代理、浏览器最终防火墙拒绝计数全部为0，无未知DNS或协议记录。本轮独立容器/卷/网络及夹具镜像已清理；仅保留版本化实验制品与报告。未知域名仍拒绝并使整轮失败；故障注入中失去绑定的内部db/redis返回NXDOMAIN，不解析到假供应商。

完整旧生产release升级未演练：本轮是 `a8b9c0d1e2f3 → a9b0c1d2e3f4` 的真实旧schema/账号升级，不能冒充旧生产版本升级。任务4.5保持未完成。

此前各轮确实失败并保留诊断，不能当作通过：CA/启动检查、地址冲突、页面切换、SSE事件名称、API与Worker事务归属、夹具固定IP重入、双栈DNS及故障注入内部DNS识别等集成问题均逐项修正。

## 独立复核与 Linux CI

最终独立复核子任务因工具账户用量限制未完成；已完成前次专项复核修正及本轮主任务人工复核，仍供用户review。

Caddy 版本的托管部署基线为 Ubuntu 26.04。提交 `d2b4a15824b51bba16ad19391987ef68f20052c5` 在 `main` 的托管 CI 上通过 `deployment` 和汇总 `verification`。部署任务构建了 `linux/amd64` 生产制品，并通过部署命令回归、小型 PostgreSQL 隔离恢复和完整隔离生产部署验证。[部署任务](https://github.com/gyh9457/Tripilot/actions/runs/40523737279/job/122257496264) · [汇总结果](https://github.com/gyh9457/Tripilot/actions/runs/40523737279)

Nginx 切换后的托管 CI 与真实服务器验收仍待确认。完整旧生产制品的跨版本升级仍待验证。

## Nginx 切换后的本地证据

macOS / OrbStack 使用 `linux/arm64` 应用快照和固定 Nginx 1.30.8 镜像，隔离验证 `90bbf91703c9` 通过。它覆盖 HTTP ACME webroot、临时 CA、HTTPS 跳转、维护和重启状态、代理身份、浏览器登录、SSE 与持久化读取。独立代理冒烟也验证了恢复证书后以新状态卷启动维护。小型 PostgreSQL 隔离恢复 `649e95ee8195` 使用既有干净测试制品通过。

这两轮是本地辅助证据。Ubuntu 托管 CI 和生产 Certbot 签发、续期与公网验收仍待执行。

## B：真实服务器验收

全部待验证：实际选定Linux主机/架构、域名/内地接入条件、公共可信证书、外部IPv4/IPv6端口及代理身份、真实LLM/MCP工具参与、一轮完整规划与刷新读取。本地测试CA、假供应商和Mac宿主结果不得代替。

A全套与托管CI完成前不得宣称工程完成；B完成前不得开放获邀访问或宣称真实生产验收完成。深入备份恢复、容量/并发、监控告警、高可用、多机、自动CD与客户端认证保持后续范围。
