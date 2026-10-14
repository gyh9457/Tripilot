# reproducible-single-host-deployment — Design

## 1. 现状与依据

只读检查基线为正常开发仓库 `/Users/guoyanhao/Desktop/AI/Tripilot` 的 `main`，版本 `dbf86bd503555dc13ba973cb3eec23bbe4c66819`，检查时无工作区改动。当前聊天目录是 `6a57` 工作树；旧 `9842` 工作树目标 change 只有未提交的 `.openspec.yaml`（spec-driven，2026-10-13），没有 proposal/design/tasks/specs。目标仓库此前没有该 change，本次复用骨架内容创建文档。

已阅读根目录及两端 AGENTS.md、`openspec/config.yaml`、正式 delivery-verification/browser-e2e-verification/production-access-safety/auth/model-use-limits 规格，以及 2026-10-12 交付基线、浏览器 E2E 和 2026-10-13 访问安全归档的方案与任务；结合 README、`docs/operations/access-safety.md`、CI 与实际实现核对：

| 现有内容 | 部署含义 |
|---|---|
| `backend/docker-compose.yml` | 开发 PostgreSQL 16、Redis 7 和可选观测服务；公开 DB/Redis 端口，PostgreSQL 挂开发初始化 SQL，Redis 未配置持久化；不含应用服务 |
| `backend/pyproject.toml`、`uv.lock` | Python >=3.14，uv 锁定依赖；Alembic 仅在 dev extra，不能假设无 dev 的生产环境拥有迁移命令 |
| `src.main:app`、`src.infrastructure.jobs.worker.WorkerSettings` | API 与 ARQ Worker 分别启动，均加载配置；数据库 URL 直接从环境读取，有开发回退，生产入口必须显式提供 |
| `migrations/env.py`、`scripts/verify-migrations.sh` | Alembic 从 DATABASE_URL 取连接；现有迁移校验使用宿主 uv/dev extra，并核对实际 heads；可复用核对逻辑，不能原样作为无 uv 的生产命令 |
| `/api/v1/health` | 固定返回 `status=ok`，只能证明请求处理进程存活 |
| WorkerSettings、锁定 ARQ | 没有项目自定心跳周期；ARQ 默认周期较长，旧 Redis 心跳键存在不能证明新 Worker 就绪 |
| `frontend/next.config.ts`、`package-lock.json`、package scripts | Next 16.3.1、Node 24.12.0 基线；目前没有 standalone 输出，生产脚本为 next build/next start |
| `frontend/src/lib/api.ts` | NEXT_PUBLIC_API_URL 否则回退 localhost；Cookie fetch/EventSource，支持 Abort 关闭流；生产须显式构建同源路径 |
| `trips.py` 事件流 | text/event-stream、no-cache，终态关闭，权限至多 15 秒复核；finally 关闭 Redis pubsub 和取消 pending；没有周期性 SSE 心跳帧 |
| `scripts/browser_e2e.py`、`tests/browser_support/bootstrap.py` | 真实 API/Worker/DB/Redis，假 LLM/MCP；固定 test 环境、HTTP、短测试 JWT、Secure=false、loopback guard，并替换 MCP 地址；不能直接用于 production 验收 |
| `.github/workflows/verify.yml` | Ubuntu 24.04，Python 3.14、uv 0.9.30、Node 24.12.0；锁定安装和迁移、测试、构建、浏览器三 job；不构建完整生产镜像 |

已有 CI 通过是应用交付基线；本 change 尚未实施，以下命令和门槛均为拟定契约，不表示已构建镜像或验收部署。

## 2. 范围、假设与完成口径

目标为单台中国内地 Linux 服务器，Docker Engine 与 Compose v2；云厂商、域名、镜像仓库、发行版、CPU 架构和规格尚未选定。初始建议 Ubuntu 24.04 LTS / linux/amd64，与现有 Linux CI 接近；arm64 需另证制品兼容，不以 macOS 构建成功推断 Linux 通过。备案、域名解析及云侧访问条件作为正式开放的前置条件，由操作者按最终厂商要求确认；不在此预设采购或法规细节。

本次只形成文档。后续工程实施完成门槛建议为 A 层全部通过、运行说明可复现、必需 CI 检查通过；无服务器时 B 层为“待验证”，不阻塞工程能力交付，但必须阻止将其宣称为已上线或开放获邀访问。B 是真实运行开放门槛，需要用户确认这一分界。

产品边界保持：Cookie JWT；关闭自注册；每用户每日 1000 次、全局每日 5000 次；无应用层模型整体输入长度、单次输出 token 或金额硬上限。现有 HTTP 正文/字段限制照旧。密码重置与生成可靠性不扩展。后续衔接为深入备份恢复、容量/并发、监控告警、高可用/多机、自动 CD 和移动认证；本次只要求更新前的数据保护提示、基本诊断与人工操作，不承诺这些后续能力。

## 3. 生产制品

推荐多阶段构建：前端独立镜像；一个后端镜像由 API、Worker、一次性迁移及账号 CLI 使用不同命令运行。同一 release 的 API/Worker 使用完全相同 image digest，不分别构建，避免漂移。迁移文件与 alembic.ini 随该后端制品分发。

- 后端：将 Alembic 移到运行依赖并同步 uv.lock；冻结安装 `uv sync --locked --no-dev`，不安装整个 dev extra 只为迁移。运行镜像含已安装虚拟环境，启动阶段不联网解析依赖；执行环境内 `uvicorn src.main:app`、`arq src.infrastructure.jobs.worker.WorkerSettings`、`alembic upgrade head` 和 `python -m src.infrastructure.cli.accounts`。
- 前端：构建 `npm ci` / `npm run build`；建议启用 standalone 输出，运行 `node server.js`，明确复制 public 与 .next/static。替代方案为保留 next start 与生产依赖，改动较少但镜像较大；standalone 的资源遗漏必须通过真实镜像页面测试发现。实施时先读仓库锁定 Next 的本地自托管文档。
- Python 3.14、Node 24.12.0、uv 0.9.30 为当前兼容基线；实施时确定精确补丁/镜像 digest、操作系统基础与目标平台，记录 Python/Node/uv、PostgreSQL 16、Redis 7 和代理的版本及 digest。不能仅使用 latest、浮动主版本标签；安全升级需显式更新记录并重新验证。
- release 清单包含 Git SHA、平台、镜像引用与 digest、锁文件摘要、公开构建配置及迁移 heads。SHA 标签便于阅读，运行以不可变引用确认；相同源码与锁文件不承诺位级相同镜像或数据自动兼容。
- 干净 checkout 构建，构建上下文白名单或严格 .dockerignore 排除私有 .env*、证书、.git、数据库、测试报告、缓存；应用运行使用非 root 用户，无源码开发挂载、reload 或宿主依赖目录。
- 不默认选镜像仓库。可以在 Linux 构建后 save/load 传递不可变制品，也可通过用户选择的仓库分发；目标主机核对 digest/版本，前端与后端作为同一 release 更新。开发机多架构构建需显式指定平台。

## 4. 单机拓扑与就绪

独立 `deploy/compose.production.yml`，不叠加现有开发 Compose。建议服务为 proxy、frontend、api、worker、db、redis，加不自动常驻的 migrate 运维服务。固定 Compose project 名使卷名稳定；生产与验证 project 必须不同。

```text
浏览器 ─ HTTPS :443 ─ proxy ─ /api/v1 与 /api/v1/* ─ api
                         └ 其余页面路径 ─ frontend
api ─ PostgreSQL / Redis ─ worker
migrate / account CLI ─ PostgreSQL（同后端制品）
```

只公开代理 443，80 用于跳转和选定证书挑战；SSH 为受限运维入口，不是应用入口。应用、DB、Redis 无宿主 ports；代理管理端口也不发布。宿主防火墙、云安全组与 Docker 实际转发规则共同验收，覆盖 IPv4/已启用 IPv6，不以 Compose 文件无 ports 代替外部检查。建议单独代理到 API 的专用网络，代理有确定地址，后端只信任该地址；DB/Redis 网络仅连接必要服务。带供应商出站的 API/Worker 网络不能误设成完全断网。

数据使用稳定命名卷：PostgreSQL 数据、Redis AOF 数据、代理证书状态（采用自动证书时）。Redis 开启 AOF，记录持久化策略及崩溃可能丢失最近写入的边界；非破坏性重启不删除队列。普通 stop/down/recreate 不移除卷；生产说明不得把 down -v 或删卷作为停止/修复步骤。持久化不等于备份，不承诺崩溃后任务恰好一次或自动恢复生成。

启动分两步：db/redis 健康 → 本轮显式迁移并核对 heads → api/worker/frontend → 内部就绪与 HTTPS 检查 → 开放入口。代理可先处于维护响应，完成门槛前不转发业务。迁移不挂在每个 API/Worker 启动脚本中，并发启动不竞争迁移。

| 检查 | 拟定语义 |
|---|---|
| DB / Redis healthcheck | pg_isready / PING；仅服务可接受连接，仍需实际 SQL 和授权连接检查 |
| API liveness | 保留 /api/v1/health 原语义，不能代表全栈 |
| API readiness | 新增 /api/v1/health/ready，有限时 SQL 与 Redis 操作，失败返回 503；响应只给必要状态，不暴露配置/密钥；代理拒绝外部该路径 |
| Worker readiness | 独立容器健康检查核对当前实例短周期心跳与 DB/Redis 访问；建议 10 秒心跳，30 秒过期，实例标识使旧实例键无法满足新实例就绪 |
| frontend / 整体 | 页面返回且静态资源可读；部署门槛综合迁移版本、当前 API/Worker 就绪与代理请求，不由一个 200 推断 |

healthcheck 设明确 timeout/start_period/retries；建议单次探测 5 秒、整体启动等待 120 秒，实际测量后调整并记录。depends_on 健康条件仅辅助初始排序，不代表运行中的依赖故障自动恢复、unhealthy 自动重启或迁移已经执行。DB/Redis 断开和停止 Worker 时对应检查应失败；恢复后在有界时间重新就绪，不能扩大为生成可靠性专项。

## 5. HTTPS、代理链与 SSE 取舍

| 方案 | 依据与代价 |
|---|---|
| Caddy（推荐候选，待用户决定） | 自动 HTTPS 和简洁代理配置减少单机证书运维；需验证所锁版本的证书获取、续期状态持久化、SSE 和客户端断开行为 |
| Nginx + 独立证书管理 | 操作者熟悉时易排障、配置控制明确；增加证书签发/续期/重载流程，需要显式配置流缓冲与超时 |

同源入口将 `/api/v1` 前缀完整转发，不能剥掉前缀；其他路径转发 Next，页面刷新深链应正常。代理保留真实 Host、Origin，重建可信 X-Forwarded-For/Proto，移除客户端自带 Forwarded 等身份头。Uvicorn 使用 proxy headers，forwarded-allow-ips 限定专用代理地址，禁止 `*` 或整个不受控私网。验证 API 感知真实来源 IP/HTTPS、伪造头不改变限流身份，且业务日志不记录认证凭据；不新增公开 IP 调试接口。

SSE 不缓存、不累积到终态再返回、不自动重试写请求；保留 text/event-stream 与 no-cache。当前 15 秒权限复核不发送保活帧，代理超时不能假设周期流量存在。选定代理后检查空闲等待至少 30 秒、跨越默认代理超时的长任务、实际进度帧、断开及重连，避免仅测即时完成。若验证发现代理必须依赖保活，限定补充 SSE 注释心跳及对应断开回归，保持现有业务事件契约。

Caddy 官方说明 text/event-stream 会即时 flush；负值 flush_interval 的低延迟模式可能不在客户端断开时取消上游。推荐先保留默认 SSE 行为，不盲设 `flush_interval=-1`。以锁定版本验证断开后上游请求结束、pubsub 和数据库连接释放（建议 15 秒内，含正在进行的权限复核），重复断开不持续积累资源；后台任务继续沿用现有授权与取消语义，断开订阅不等于取消生成。重连读取已有状态/进度，刷新读取数据库结果，不重复入队。官方依据：[Caddy 流式代理与请求头](https://caddyserver.com/docs/caddyfile/directives/reverse_proxy)、[Compose 启动排序](https://docs.docker.com/compose/how-tos/startup-order/)、[Next 自托管](https://nextjs.org/docs/app/guides/self-hosting)；实施仍需针对锁定版本确认。

## 6. 配置与秘密

| 类别 | 例子 | 传递与变更 |
|---|---|---|
| 公开构建配置 | NEXT_PUBLIC_API_URL=/api/v1；NEXT_PUBLIC_REGISTRATION_ENABLED=false | 前端构建时固定，写 release 清单；重启容器不能改 bundle，变更须重建 |
| 服务端运行配置 | APP_ENV=production、COOKIE_SECURE=true、精确 HTTPS CORS_ORIGINS、FRONTEND_URL、HTTPS LLM_BASE_URL、LLM_MODEL、1000/5000、DATABASE_URL/REDIS_URL | API/Worker 一致，显式提供内部主机/数据库，拒绝缺失关键部署值；配置变更重建容器 |
| 秘密 | JWT_SECRET、DB 密码/带密码 URL、LLM_API_KEY、AMAP_MCP_KEY | 仅服务器私有运行文件或秘密注入；不进入版本记录的值字段 |
| 验证专用 | 临时测试 CA、假供应商 key、测试地址 | 仅隔离 overlay/网络与浏览器信任，不能出现在正常生产配置或镜像 |

拟提供 `deploy/.env.production.example`（公开变量与空秘密占位）和 `docs/operations/single-host-deployment.md`。模板复制到仓库外、权限 0600 的运行文件，由操作者填写，不读取或改写现有 backend/.env/frontend/.env.local。最小选择是受限 env_file；Compose secrets 可减少文件分发暴露，但应用目前无 *_FILE 读取，采用它需要明确加载实现，本次不默认引入云秘密服务。

密钥不得作为 Docker ARG/ENV 构建输入、镜像层、前端值、Git 内容或 shell 字面量。env_file 注入是运行时环境，Docker 授权操作者可 inspect，不宣称它加密隐藏秘密；限制宿主与 Docker 访问。避免把真实秘密用于镜像验证。

校验使用 `docker compose ... config --quiet`，不输出展开的 config、config --environment、env、inspect 环境、set -x、curl -v 或认证响应正文到报告。失败错误也需去除连接串和 key；代理访问日志避开查询令牌、Cookie 和供应商 URL；镜像检查仅报告是否命中合成测试秘密，不打印值。账号密码交互输入，自动化使用可信秘密源 stdin。

保留 API/Worker 现有生产启动校验，前端注册 false 与后端一致；测试随机 JWT 同样满足 >=32 字节，HTTPS LLM 假端点同样通过正常校验。不以 development/test、Secure=false、通配 CORS 或关闭 TLS 验证来获得生产测试成功。

## 7. 初始化、更新与故障操作契约

以下路径与服务名是实施目标，当前尚不存在，不能现在执行；后续运行文档必须给出从干净版本检出、模板填写到停止的完整命令，并逐条列出前置条件和预期结果。这里用 `dc` 表示绑定固定 project、生产 Compose 和仓库外运行文件的命令；调用时关闭 shell tracing，变量只含非秘密路径/版本。

```bash
dc() { docker compose --project-name tripilot-production \
  --env-file "$TRIPILOT_RUNTIME_FILE" -f deploy/compose.production.yml "$@"; }
dc config --quiet
dc up -d db redis
dc run --rm --no-deps migrate alembic upgrade head
# 必须另外核对数据库实际 heads 与本 release heads，非零则停止流程。
# 随后启动应用；代理在整体检查通过后启用业务路由。
dc up -d api worker frontend
dc run --rm --no-deps -it api python -m src.infrastructure.cli.accounts create reviewer@example.com --display-name Reviewer
dc up -d proxy
dc stop
# 再启动必须遵循本轮迁移、版本核对和就绪步骤，不单凭旧容器状态。
```

shell 示例中的迁移、核对、启动必须在实施入口以 fail-fast 串联；独立手动运行时操作者确认每步成功才继续。每次初始化/更新都 `run --rm` 创建新的迁移执行；数据库本来已到 head 可正常无操作成功，但不能复用旧 Exited(0) 迁移容器状态。启动前确保 DB/Redis 就绪，migration 与账号 CLI 的镜像/config 与本轮 API/Worker 一致。

空库初始化：获取指定制品 → 校验公开配置与必需秘密存在（不打印）→ 建卷/数据服务 → 显式迁移及版本核对 → 可信 CLI 开通账号 → 起应用/就绪 → HTTPS 登录与受保护接口 → 开放路由。CLI 的已有 create/list/disable/enable 语义不变，不新增在线邀请系统。

更新：准备并核对新制品和配置 → 记录旧版本与 DB heads → 确认可用数据保护点及恢复责任人（备份恢复演练后续专项）→ 进入维护/阻止新请求 → 等待现有任务完成或有界停止 Worker，记录未完成任务风险 → 停旧 API/Worker/frontend → 起数据服务并为目标版本运行新迁移 → 核对 heads → 起同版本新应用 → 门槛检查 → 开放入口。默认接受短暂维护窗口，不承诺零停机。迁移失败不启动新应用；部分 DDL 可能已经生效，不能假设全部回滚。

停止：维护入口、停止接受业务，给 Worker 有界退出时间（实施核对现有 ARQ job timeout 与 stop_grace_period），再停止应用和数据服务，保留卷与版本记录。强制终止的在途任务不承诺自动恢复；恢复时人工核对已有状态，沿现有重试操作处理。

故障：配置失败仅报告变量名；依赖不可用查内部健康与脱敏日志；迁移失败保留记录、维持维护，不盲目 downgrade；应用失败只有确认新 schema 与旧代码兼容才恢复旧制品，否则修复前进或按独立恢复方案处理数据。停止操作不会删除数据，但迁移本身可以改变数据，不能用保留卷保证升级无风险。

## 8. 分层验证与证据

### A：无真实服务器可完成，工程实施必需

Linux 干净 checkout/CI 使用本轮独立 project、临时卷、无真实秘密；构建下载与业务验证分阶段。macOS 可以先做辅助检查，必须记录宿主/容器平台，不替代 Linux A，更不替代 B。

1. 冻结构建所有镜像与 release 清单；锁文件不一致失败；检查无私有配置、开发挂载/热重载，API/Worker/migrate digest 一致。正常入口在不安全配置下拒绝启动。
2. Compose quiet 校验，空库显式迁移到本轮 heads；再从明确旧 release 的含账号/会话/行程/额度数据库更新，核对数据和 heads。故意失败迁移及旧迁移成功容器存在时，本轮仍失败且新应用不开放。
3. 正常生产入口、实际镜像、APP_ENV=production、安全 Cookie、精确 HTTPS origin；测试 CA 签发并由浏览器/客户端显式信任的本轮域名证书，不能 ignoreHTTPSErrors 或 curl -k。生产 Compose 仅由隔离 overlay 改入口端口、域名/证书与外部供应商去向，不改安全约束、业务响应、持久化或应用版本。
4. CLI 创建非敏感账号，浏览器真实登录，受保护接口可读；未登录拒绝、关闭注册、错误来源拒绝。断言 Secure/HttpOnly/SameSite、前端同源 /api/v1，不在 HTTP 传认证 Cookie，refresh/logout 可用。
5. 使用确定性协议假 LLM/MCP 完成真实队列/Worker/持久化规划，观察 SSE 进度及失败终态，空闲流、断开释放、重连、刷新结果；不可拦截业务 API 或预存结果满足成功。
6. 重建应用和数据容器、不移除卷，再登录读取原账号/会话/行程，核对模型额度和 Redis 验证标记保留；停止/重启不再生成同一已完成行程。检查 DB/Redis/Worker 故障使对应就绪检查失败；端口/伪造头验证通过。
7. 有界失败、超时和取消均返回失败；保存脱敏版本/命令/结果及已产生诊断，仅清理本轮资源。新增部署验证 job 纳入必需汇总，保留现有三个 job，不引入付费秘密。

**既有 E2E 的复用边界：**复用场景、严格协议假服务和断言，不原样复用 bootstrap 固定 HTTP 环境与 loopback socket guard。建议独立部署验证入口以相同生产镜像的正常命令运行，将硬编码 `https://mcp.amap.com/mcp?key=...` 在本轮隔离网络解析到假服务 TLS 网关；用仅本轮信任的 CA、匹配主机名证书转发到既有 MCP 假服务，LLM 使用明确 HTTPS 假端点。这样不新增生产 fake 开关，也不改生产镜像代码。测试 CA/解析覆盖仅在 overlay 中，退出即删除，正常生产不得信任它们。

这一路径需要先做有界可行性检查：核对锁定 Python/MCP/LiteLLM 证书信任方式、DNS、容器网络和浏览器字体请求。既有 Python guard 只允许 loopback，不能声称在容器中仍有效；采用本轮网络层默认拒绝出站，仅放行内部服务，并记录被拒绝尝试使整轮失败。还须主动演示恢复真实 MCP 地址/未知模型地址、捕获阻断异常后验证仍失败。依赖下载在隔离之前完成，业务验证无公网路由，浏览器出站也受控；静默工具降级不能通过。

若 DNS/TLS 方案不可行，先提出测试专用启动器注入 MCP 去向的具体替代设计供 review；仍需单独正常入口 production smoke，并明确注入测试不覆盖正常供应商选择路径。不得改生产校验或伪造业务成功来“复用”E2E。

### B：真实服务器及域名后完成，开放访问必需

当前全部待验证；不因本地/CI/macOS 成功勾选。准备选定 Linux 服务器、架构、域名解析/备案条件、可信证书及真实服务端凭据后：

- 从版本清单安装，在实际 Linux 主机启动、迁移、核对持久化和日志保护；记录主机 OS/架构、Docker/Compose、镜像 digest，不记录密钥。
- 外部浏览器/客户端验证公共可信证书链、域名、HTTPS 跳转、Cookie；外部探测实际端口，内部 DB/Redis/API/Next/代理管理端口不可达，SSH 符合运维来源限制。
- 核对真实反向代理 IP/HTTPS 身份与伪造转发头拒绝效果；真实 LLM/MCP 的 DNS/TLS/协议可用，工具调用不能降级后算通过。
- 获邀账号完整规划，实际 SSE 进度到终态，刷新及重新进入读取同一保存结果；记录供应商连通证据与必要用量，真实测试计入 1000/5000，不扩展为质量/容量评测。

最终运行说明提供每项命令/操作、预期结果、超时、失败处理与证据位置。工程验证记录分别展示 A/B 状态，B 等待时写资源条件、验收步骤和责任人待安排，不声称应用已经生产可用。

## 9. 实施文件与 review 决定

实施范围：两端 Dockerfile/.dockerignore、后端生产迁移依赖与锁文件、前端 standalone 配置、独立 deploy Compose/代理/无密钥模板、有限就绪与 Worker 心跳、部署操作/验证入口及其专用夹具、CI 汇总、README 与单机运行说明。只在验证发现必要缺口时调整 SSE 保活，不重构业务流程。用户已授权实施，以上文件在当前隔离工作树实现；具体证据与未完成项见 verification.md。

实施采用的取舍（后续 review 可调整）：

1. 采用 A 为工程完成门槛、B 为开放访问门槛，B 待验证不表示真实服务器验收完成。
2. 采用 Caddy；若选择 Nginx，需同时接受独立证书续期与重载步骤。
3. 采用一个含 Alembic/CLI 的后端运行制品与 Next standalone；替代为独立迁移制品或 next start，但分别增加版本协调或镜像体积。
4. 以 Ubuntu 24.04/linux/amd64 为首次支持基线、先用本地构建与 save/load 的厂商无关分发，并接受人工维护窗口及 schema 兼容性决定回退。
5. 采用隔离 DNS/TLS 假服务验证路线；先验证可行性，失败则先 review 替代方案。运行秘密先采用仓库外权限受限文件，不绑定云秘密管理服务。

云厂商、服务器规格、正式域名和镜像仓库可在 B 前确定；这些不是已确认采购或部署决定。
