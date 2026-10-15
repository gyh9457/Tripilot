## Context

动机见 [proposal.md](proposal.md)。这是跨 API、Worker、持久化和前端的架构方案；本文件记录推荐决策及实现机制；方案经用户确认后实施，实际工程证据见 [verification.md](verification.md)。

### 仓库核对与证据

2026-10-14 核对目录 `/Users/guoyanhao/.codex/worktrees/5c4a/Tripilot`，detached HEAD `0fef8fa7b98279aa7919edb0319105569b2974d0`，检查开始时 `git status --porcelain` 为空。已读根、backend、frontend 的 AGENTS.md 和 openspec/config.yaml；方案阶段仅创建该 change 文档；随后获准实施并完成应用修改与工程验证，正式 specs 和归档状态保持原样。

下表路径相对仓库根，行号基于上述 HEAD；“已有”仅代表源码或既有验证记录支持，不代表本轮重新执行测试。

| 调用链 / 已有能力 | 缺口 | 本次补齐与源码证据 |
|---|---|---|
| Cookie JWT、受邀账号与付费入口频率限制 | 次/分钟不是在途数量；未见活动任务准入 | `backend/src/presentation/dependencies.py:150` 起 `get_paid_user`；`config.py:55` 起 15/60 每分钟与1000/5000每日配置。复用认证/限频，另加共享容量 |
| 主入口 turns；先保存用户消息再解析；失败重试从服务端恢复输入 | 检查活动行程与开始生成之间有竞态；重复消息仍解析 | `application/use_cases/conversation_turn_use_case.py:111` 的读取检查、`:140` 保存、`:160` 解析、`:165` 才检查已完成助手消息、`:185` 创建；`:214` 重试。准入及去重在外部调用之前 |
| 同会话 Trip upsert；数据库会话唯一约束；消息主键 on-conflict 防重复写 | 唯一 Trip 不等于唯一生成；并发 upsert 可失败或多次入队，已有任务被覆盖 | `trip_use_cases.py:89` 起重置需求并保存；`persistence/models.py:45` 与迁移 `b2c3d4e5f6a7_trip_conversation_unique.py:40`；`conversation_repository.py:212`。复用约束并加入操作和当前运行的原子保护 |
| save 内 commit，然后入队 | DB 与 Redis 无事务；入队失败后保留 PLANNING；入队结果丢失存在歧义 | `trip_repository.py:125`、`trip_use_cases.py:97`、`:113`；`jobs/queue.py:45` 起。增加持久化 dispatch 状态、确定 job_id 及执行前核验 |
| ARQ 超时300秒、退出等待300秒；任务内捕获普通异常/取消 | 项目未显式设置 max_jobs/max_tries/retry_jobs；任务前置、保存、进程强杀不一定完成失败回流 | `jobs/worker.py:23`；`jobs/tasks.py:44`；`trip_use_cases.py:171`。显式执行限制及单运行声明；不把框架默认值当容量承诺 |
| Redis run_id、序号与终态快照防迟到进度覆盖，活动TTL两小时 | 新UUID可以覆盖旧run；Redis故障 `_run_is_current` 放行；临时进度不是可靠容量真值 | `jobs/progress.py:47`、`trip_use_cases.py:217`；`jobs/queue.py:52` 进度claim失败继续入队。运行真值转为DB，进度继续尽力发布 |
| 生成图两次校验尝试、工具循环三步；工具逐个 await；补图逐日 await | 没有单任务并行扇出证据；多个任务和API解析仍叠加外部调用 | `llm/graph.py:160` 工具循环、`:271` 降级、`:318` 图；`llm/cover_image.py:66`；`llm/planner.py:67`。不新增内部并行，所有调用边界共享限额 |
| 模型实际请求前每日原子消费，SDK重试关闭，总调用120秒 | 配额不是瞬时并发；API解析不受Worker数量约束 | `llm/client.py:105`、`:117`、`:143`；`model_quota.py:32`；`llm/requirement_parser.py` 也使用同一client。保留原配额，外部permit取得后再消费配额 |
| MCP进程内速率桶、建连/列工具10秒、工具30秒、限流退避、AsyncExitStack关闭 | 请求速率不限制慢请求在途数；跨进程不共享；建连时取消清理需要验证 | `llm/mcp_bridge.py:60`、`:73`、`:230`、`:312`。共享MCP会话容量并验证初始化取消；原速率限制保留 |
| SQLAlchemy每进程惰性engine/session；请求session关闭有取消shield | 池使用库默认值；Worker读取后可能跨长模型调用保留事务；SSE依赖session可能长驻 | `persistence/database.py:21`、`:40`；`jobs/tasks.py:44`；`routes/trips.py:179`。短DB事务，显式池预算与shutdown dispose |
| Redis pubsub finally关闭，SSE取消pending iterator；认证15秒短session复查 | get_redis每次新建client；publisher/progress也自建client，未见统一close；queue惰性pool初始化竞态 | `routes/trips.py:247`、`:275`；`dependencies.py:94`；`jobs/{publisher,progress,queue}.py` 构造与 `_get_pool`；`presentation/app.py:16`、`worker.py:16`仅观测/就绪shutdown。改为进程生命周期管理，释放pubsub而非每条流销毁共享池 |
| 前端网络TypeError至多重试一次同message_id，pendingTurn保留ID；行内retry ref拦重复点击 | 多标签页无共享锁；retry入口无ID；已明确失败和响应未知需区分 | `frontend/src/lib/assistant/requirement-adapter.ts:45`；`components/trips/conversation-input.tsx:393`；`lib/api.ts:268`。服务端保证幂等，前端只改善交互 |
| EventSource带Cookie，abort关闭；4xx探活停止，网络/5xx原生自动重连 | 持续断流可能无限重连；需限定预算并恢复只读状态 | `frontend/src/lib/api.ts:132`、`:185`。有界重连，不自动重新提交生成 |
| HTTP/Worker trace、生成与LLM/MCP指标、运行进度已有 | 缺少共享等待/执行数量、容量拒绝、排队耗时与中断结果 | `observability/metrics.py:38`、`:141`；tracing/generation模块。扩展现有日志/指标，不建新看板 |

表内后端省略路径均在 `backend/src/` 下。部署 [运行说明](../../../../docs/operations/single-host-deployment.md) 与 `deploy/compose.production.yml` 当前为一个 API 进程、一个 ARQ Worker 进程，未显式请求/任务并发配置，PostgreSQL16、Redis7 AOF。单机并不意味着只能有一个API进程，准入必须通过双API进程测试。

锁文件为ARQ 0.28.0；方案只读检查阶段未安装后端依赖，当时核对该版本的[上游Worker源码](https://raw.githubusercontent.com/python-arq/arq/v0.28.0/arq/worker.py)：默认max_jobs=10、max_tries=5、retry_jobs=True，Retry与未被任务捕获的取消可重新投递，普通异常结束为失败。现有生成用例捕获取消并可能返回，因此ARQ结果不能直接替代业务成功/超时判定。[入队源码](https://raw.githubusercontent.com/python-arq/arq/v0.28.0/arq/connections.py)支持_job_id和_expires，相同job/result键存在时返回None；当前queue未传_job_id。源码核对是机制证据，实施时仍须在锁定安装环境验证接线。

正式规格核对：trip-generation 保留 PLANNING/GENERATED、失败消息与进度契约；conversation-session 已要求消息幂等；model-use-limits 固定实际调用额度与超时；production-access-safety 规定限频/设施故障关闭；delivery-verification、browser-e2e-verification 规定隔离和出站防护；end-to-end-observability 规定关联、低基数与隐私。

历史证据分别见归档 [交付基线](../2026-10-12-delivery-verification-baseline/verification.md)、[浏览器主路径](../2026-10-12-browser-e2e-main-flow/verification.md)、[访问安全](../2026-10-13-production-access-safety/verification.md)。部署 change [tasks](../../reproducible-single-host-deployment/tasks.md) / [verification](../../reproducible-single-host-deployment/verification.md) 仍未归档：本地生产镜像隔离验证已有记录，但旧生产release升级、干净Linux/托管CI复核及真实服务器验收仍有未完成项。不得把“已实现可复现部署”写成“所有部署验收通过”。既有 `scripts/verify-deployment.py:104` 起验证3次SSE断开、Redis订阅及idle事务释放，可以复用。

## Goals / Non-Goals

目标：跨进程原子准入、完整操作幂等、等待/执行/外部资源有界、有限异常收尾、可观测验证和单机参数校准。

技术边界：保留Trip两态，使用独立运行记录表达执行生命周期；终态释放与失败消息在DB内一致。SSE是订阅，关闭页面不取消生成。本次只将未完成操作结束为失败并允许用户显式新操作，不恢复执行、自动重生成或建设取消/任务重试平台。进程状态未知时宁可暂留容量并维护处理，不以TTL猜测旧调用已经停止。高可用、扩缩容、质量评测和调度平台是后续能力。Cookie JWT、每日1000/5000、现有输入/输出/金额边界原样保留，密码重置无改动。

## Decisions

### 1. 三种适合单机的方案

| 方案 | 原子性与多API正确性 | 故障行为 / 复杂度 | 取舍 |
|---|---|---|---|
| **推荐：PostgreSQL操作/运行记录与短事务容量保护，ARQ执行，外部permit也持久化** | 固定容量保护行 `FOR UPDATE` 串行化检查与状态变更；唯一操作键/当前运行防重；多进程共享真值 | 新迁移及专用事务仓储；DB/Redis不能原子提交，采用确定job_id和失败终态保护；DB故障拒绝新工作 | 与任务、消息同库，少一种容量真值；短事务不跨外部await；当前规模足够 |
| Redis Lua计数/租约与ARQ，DB存业务状态 | 单脚本可原子检查用户/全局，进程共享 | DB/Redis补偿、租约到期与旧进程继续执行、计数修复、Redis数据丢失需额外保护；复杂度较高 | 若后续准入成为DB瓶颈再评估；不能把TTL自动释放当作严格并发证明 |
| 只设ARQ max_jobs + 进程内Semaphore + 前端按钮 | 只限制各进程局部，无法约束积压/多个API解析/同用户独占 | 最少代码；API重启锁丢失，DB/队列歧义未解决 | 可作辅助，不能满足本次正确性目标 |

不使用 `COUNT → INSERT` 无锁模式，不在外部网络调用期间持有数据库锁/连接，不引入通用outbox转发器。仅增加为本次准入和失败收尾服务的最小持久化记录。

### 2. 五种数量与建议初值

| 数量 | 语义与控制 | review用保守初值（非实机承诺） |
|---|---|---|
| HTTP在途 H | 每API进程Uvicorn连接/任务保护，SSE也占连接；是局部资源保护，不是业务队列 | 一个API进程 `limit-concurrency=32`，按实际锁定Uvicorn语义验收；第二API只用于跨进程测试 |
| 活动容量 A / 单用户 U | API解析中的预约、dispatch_pending、queued、running、异常待确认一起计数 | A=4，U=1，保证 U<A；不足不等待HTTP |
| 等待 Q | dispatch_pending + queued，不含解析预约；Q≤A，执行R时 Q≤A−R−预约/待确认 | 不另建第二队列阈值，A与W已使等待有界；Worker停机最多A项等待 |
| 正在执行 R / 全局 W | DB声明running后才执行；ARQ每进程max_jobs配合DB全局声明 | 一Worker进程 W=1；即使误多开Worker，DB执行声明也不得超过W |
| 模型在途 L / MCP会话 M | API和Worker共享permit；M覆盖建连、initialize、schema、工具与补图会话，当前串行使工具在途≤M | L=2（留API解析与生成各一条的余量，但不做优先预留），M=1；总外部请求在途≤L+M |
| 每日模型配额 | UTC日界、每实际请求前消费，失败不退回 | 用户1000、全局5000，复用现有配置 |

活动工作在首次外部解析前预约，避免用户用多个解析请求绕过生成任务上限；非生成轮次及旧 `/trips/parse` 在响应/失败后释放预约，不进入ARQ。预约转生成使用同一名额，容量已满时已有预约仍可转queued。读取/登录/使用量查询不占业务活动名额。用户同一时刻仅一个活动工作是推荐产品选择，会拒绝其在其他会话中的并行解析；单用户不会占满全局，但不承诺严格轮转公平或防多个账号串通。

参数关系：0<U<A，0<W≤A，L/M均正；单Worker的max_jobs=W。H是每API进程且包含SSE，增加API进程须重算总连接/DB预算，业务A/W/L/M不能随进程翻倍。Uvicorn的过载503属于 `http_overloaded` 类别，默认框架正文与业务JSON不同；客户端以503兜底反馈，运行日志区分两种来源。不承诺总TCP连接恰好等于H。

建议每进程SQL池size=5、overflow=0、pool_timeout=5秒；API+Worker基线最大10，另留迁移/运维连接余量，实际PG max_connections先读配置再核算。Redis每API共享池建议16（预留SSE pubsub），Worker业务池8，ARQ池单列预算；各操作socket超时有界，pubsub订阅不按普通短命令读超时处理。模型HTTP池最大连接与L相配，MCP每会话transport有界并关闭；LiteLLM及MCP锁定版本的客户端注入/close API在实施时用本地源码核对，不新增SDK，不凭通用httpx默认值断言已生效。

模型保留120秒，任务保留300秒。建议解析操作总期限150秒、排队期限600秒、期限扫描间隔5秒、permit等待至多5秒，MCP建连/单工具保留10/30秒；总期限包括permit等待、现有重试/退避和最终保存预算。超过期限结束为超时，不扩大现有校验/工具重试次数。慢服务使R/L/M保持上限，随后A饱和而明确拒绝，不能积累无界permit等待者。

### 3. 操作身份与持久化真值

最小新增操作记录包含 operation_id、user_id（仅内部）、conversation_id（旧parse可空）、kind、请求语义指纹、状态、当前run_id、owner_instance、created/started/finished/deadline、结果或安全错误。指纹只检查同ID载荷一致性，不用于合并不同ID的文本。保存解析结果以重放轮次；不得把该业务内容写到日志/指标。生成运行复用现有UUIDv7 run_id作为ARQ `_job_id`，进度也沿用此ID。容量查询从活动记录/permit计算，不同时维护无约束的加减计数器。

短事务固定顺序先锁全局容量保护行，再检查操作键、会话当前运行、用户/全局容量，最后写记录和必要的业务内容；所有状态迁移、permit取得/释放、终态提交遵守同一顺序。每日额度事务保持现有锁序，不能嵌套在容量锁内。仓储现有自动commit不能组合为同一事务，增加专用应用事务接口，只改相关写路径，保留其他仓储行为。

公开operation_id使用客户端UUID（轮次即message_id），记录以该ID全局唯一；同时绑定用户、操作类型、会话及载荷。另一用户的ID冲突返回404且不得复用其结果；同用户跨类型/会话复用ID返回idempotency_conflict。轮次使用已有message_id；直接创建 `POST /trips` 及 `POST /conversations/{id}/generation/retry` 新要求 `Idempotency-Key: UUID`；缺失/非法422。旧parse也接受必填该header，防网络重试额外调用。三入口互相检查同会话活动操作，不留兼容绕过口。

- 相同键相同载荷已完成：返回持久化原轮次/创建响应，不再解析、扣每日额度或入队；可附当前运行状态用于展示。新建Trip仍201，复用Trip仍200；重放保持原响应状态。
- 相同键仍解析/提交中：409 `operation_in_progress`，附operation_id和恢复读取入口；不等待第二条长HTTP。已确认接收的生成返回原Trip/run_id，即使它仍queued/running。
- 同键不同载荷：409 `idempotency_conflict`；不同键同会话活动：409 `generation_in_progress`，只给所属用户当前运行标识。
- 不同键相同文本：是新的用户意图；终态后允许新生成（仍复用Trip id，换run_id）。活动期间拒绝，不能隐式覆盖。
- 发生在准入前的容量拒绝不占操作键、不写用户消息，可在容量恢复后复用该键。准入后确定失败保留失败结果，同键重放失败；显式重新尝试生成新键。响应未知保持旧键，先查 `GET /operations/{id}`，仅归属用户可读。

操作查询返回 `operation_id/state/trip_id/run_id/error`（适用时）；state枚举为reserved、dispatch_pending、queued、running、suspect、succeeded、failed、timed_out、interrupted，不公开全局容量或其他用户细节；成功轮次的原解析与消息响应由提交重放取得。新运行状态不扩展Trip.status：reserved、dispatch_pending、queued、running为活动，succeeded、failed、timed_out、interrupted为终态；suspect是待确认的活动占用。当前运行写入与结果/消息提交在DB中核验并条件更新，Redis进度丢失也不能让旧Worker写新Trip。

### 4. 接纳、提交、入队和执行

1. 完成认证、归属和字段校验；短事务准入并持久化用户消息/操作预约；返回事务外执行解析。先读已完成操作，确保重放不调用解析。
2. 解析结果不触发生成：短事务保存结果/助手消息并终态释放。触发生成：短事务保存解析、Trip需求、run_id、待派发及轮次回复，一起提交，保留活动名额。
3. 使用确定job_id有界入队，设置队列有效期限与业务queue_deadline一致；成功把dispatch_pending转queued。Worker可能先开始，queued更新只能条件执行，不覆盖running/终态。
4. 入队报错/超时：短事务检查运行。返回None不得直接视为失败：核验同run_id的job/result与DB记录，证实是相同已派发任务则复用；无法核验返回admission_unavailable并保留原操作，不创建替代job。仍pending/queued且尚未被Worker声明时，原子写queue_failed失败消息、结束操作/运行并释放；迟到job执行前见终态直接no-op。若Worker已经声明running，视为已接收，返回原任务而非虚报入队失败。不能可靠查DB时返回503 `admission_unavailable` + operation_id，前端查状态后恢复，不能新建键盲目重试。
5. Worker短事务只允许当前、未过期的pending/queued运行一次转running；超W时延期同job的调度尝试（不算业务重试、不增加外部调用），受排队期限约束。显式设置ARQ `retry_jobs=True`，仅未取得执行名额时抛Retry(defer=2秒)，`max_tries=ceil(queue_timeout/2)+2`（600秒配置为302）；每次重入先做DB当前运行声明，取消导致的框架再次投递不得再次执行业务。业务异常记录终态并结束，不请求ARQ重试。队列期限或尝试耗尽均由限定的期限收尾记录为失败；锁定ARQ 0.28.0的超时/取消/Retry接线在实施首阶段回归，不能依赖默认值。正常单Worker配置不应走执行名额冲突。
6. 成功保存结果/终态或失败消息/终态在短事务一起提交，再释放活动名额；使用run_id条件写。所有前置跳过、软删、超时、取消、异常也要结束所属运行；软删不立即释放仍执行的调用，待退出再释放，不作为用户取消API。

无自动outbox补发。DB提交后API崩溃未入队，由期限收尾为interrupted/dispatch失败，用户显式新操作；相同ID重放不能重新派发。Redis里的废弃job必须按确定ID清理或到期淘汰，分别观测原始队列工件与有效等待任务，不能用逻辑A上限冒充Redis工件永不积累。

### 5. 外部permit和进程异常收尾

模型permit在共享边界取得后才消费每日配额；额度失败立即释放，等待permit不扣配额。实际请求失败/超时仍按现有每日策略不退额度。每个新降级/校验重试请求重新取permit，释放必须匹配唯一owner token、幂等且不得负计数。MCP permit覆盖整个会话，连接初始化失败/取消也关闭已打开的AsyncExitStack；保留速率桶与现有业务降级，不将容量拒绝混入普通MCP故障从而无限降级。

permit行在短DB事务中分配，网络执行时没有DB连接占用。达到L/M时有限等待，超时作为 `external_capacity_unavailable`；生成已接收则持久化任务失败，API解析则返回503。每个外部操作受所属操作/任务deadline约束，退出清理完成才释放permit；MCP permit代表会话资源，比仅tools/call计数更保守。

普通异常/可捕获取消使用finally和独立短事务收尾；原事务失败后先rollback，不能依赖已损坏session。DB不可用则不能证明释放，保留占用并停止新工作；恢复后有界复核。终态发布失败不反向改DB真值，重新进入读取持久化终态。

**不能仅TTL回收正在调用的容量。** 持久化owner_instance和deadline；排队无执行owner的过期操作可由API/Worker的有限周期清理直接条件终态，迟到job被DB挡住。超过deadline并经过15秒清理宽限，正在执行/解析或持有外部permit的owner先标suspect，拒绝其新调用/写入，仍计数。正常退出确认清理后释放；SIGKILL后以本机进程管理或维护重启确认旧owner确已退出再结束为interrupted并回收。只凭心跳失联不得放行替代调用。

基线运行一个Worker：Worker重启和API整体维护重启时，先确认旧实例停止、完成旧实例定向收尾，再开放接纳；已有部署维护流程可复用。多API下单进程重启不能顺便回收其他实例，无法证明已退出的owner保持suspect，运维停止全部相关实例后运行有界reconcile。任务deadline后仍无法停止的进程由单机监督/运维终止，并记录恢复时长。清理入口只终结操作、发布/补齐失败和清除本次permit，不重新执行任务。

这避免强杀后永久占用，同时明确自动化边界：任意暂停进程、数据库持续不可用不会保证自动恢复可用性。SDK取消只证明应用在途结束，无法证明供应商远端立即停止计算或不计费。容量保证针对应用实际发起且尚未退出的调用；假服务报告服务端观察作为测试证据，远端残留计算不是本机严格可控资源。

### 6. API、前端及SSE反馈

| 情形 | HTTP / 稳定错误码 | Retry-After与界面 |
|---|---|---|
| 原入口频率限制 | 429 `rate_limit_exceeded` | 保留现有窗口秒数，手动重试 |
| 每日额度耗尽 | 429 `model_quota_exceeded` | 保留UTC reset_at / 距日界秒数 |
| 用户活动上限 | 429 `user_concurrency_exceeded` | 不估计任务完成时间，不附Retry-After；提示等待当前操作结束 |
| 全局活动满 | 503 `system_capacity_exceeded` | 建议5秒Retry-After，仅最低重试间隔，不保证恢复，手动重试 |
| 外部permit等待耗尽 | 503 `external_capacity_unavailable` | 5秒最小间隔，已接收生成走失败消息而非改原HTTP |
| 同键处理中 / 同会话新操作 / 键冲突 | 409，上一节错误码 | 无Retry-After，提示查看当前操作或重新创建意图，不能循环提交 |
| DB/队列准入不可用 | 503 `admission_unavailable` / `queue_unavailable` | 无可靠恢复时间；有operation_id先查结果，已确定失败才新键 |
| 已接收任务执行失败/超时/中断 | 原接纳响应保持成功；运行查询与失败消息携安全原因 | 退出生成态、恢复交互；用户显式重试，不自动重新生成 |

HTTP请求已被Uvicorn挡住时用普通503服务繁忙兜底，不能伪装每日额度。新增结构化错误沿用 `{error,message}`，可附本人operation_id/run_id，不能泄漏全局用户活动。排队/执行展示沿用现有queued/started进度，持久化运行状态补齐进度TTL失效后无尽PLANNING等待。

前端：一次用户动作生成一次ID，连续点击由本地pending阻止；TypeError最多一次原ID网络重试；409/429/503不自动重提交；解析明确失败的“重试”创建新ID，结果未知复用旧ID并恢复查询；重试按钮也固定ID至结果确定。跨标签页不同ID由服务端活动限制拒绝，同ID则重放。禁止内容哈希合并。

SSE断开仅关闭pubsub/iterator/连接名额，后台运行及业务名额继续。请求初始读取后释放session，认证复查保持独立短session；shutdown关闭共享Redis/ARQ/HTTP资源及dispose DB。原生EventSource需改成有界重连（建议最多3次，或累计30秒，任一达到即停）；结束后提示重新连接/重新进入，读持久化状态；重连不提交生成。反复断开以资源回落到基线证明释放，不只验证finally被调用。

### 7. 最小诊断与验证设计

复用现有OTel与安全结构化日志：活动/预约/等待/执行/suspect/模型permit/MCP会话数量（共享DB快照，不把每API同一全局值相加）、接纳/拒绝原因、queued_at/started_at/finished_at推导的排队与执行耗时、成功/失败/超时/中断/入队失败结果。run_id/operation_id/trip_id只做关联日志/trace，不作为指标label；不增加用户ID、prompt、工具参数、Cookie、密钥或异常原文。诊断导出失败不影响业务真值。

优先复用 `backend/tests/browser_support/fake_services.py` 的真实OpenAI/MCP协议、gate与违例记录，以及 `scripts/browser_e2e.py` / deployment隔离编排与出站防护。扩展测试专用控制：按场景/操作选择延迟、进入通知、显式release barrier、协议错误/HTTP失败、挂起直到客户端超时、当前/峰值及start/end事件。计数finally递减、控制reset仅在无在途时允许；测试控制入口不进入正常生产镜像/入口。现有夹具固定厦门文本不能承载多用户所有场景，增加确定测试fixture而非无条件通用成功响应。

测试客户端用已有Python asyncio + HTTPX + pytest，允许使用标准库统计/资源采样；先不引入k6/Locust。只有本地高负载时证明驱动本身成瓶颈才另提工具选择。使用事件/barrier放行证明竞争，不靠随意sleep猜测并发；所有等待设总deadline，失败保留诊断并清理本轮进程/卷。

| 场景 | 单元职责 | 必需真实集成证据（API+Worker+PG+Redis+假协议服务） |
|---|---|---|
| 多用户同时提交、刚好A和A+1 | 状态分类、错误映射 | 双API并发、阻塞Worker占W，记录所有响应与DB有效活动峰值≤A；超过者未写消息/未新增job |
| 用户U与U+1、同ID并发及多标签页意图 | ID生命周期、指纹冲突、重放 | 同用户多个会话、同ID相同/不同载荷；只一次解析/生成/扣额度，最多一个当前run |
| 慢LLM/MCP、permit达到L/M | deadline、permit释放幂等 | API解析与Worker并发抢L；可临时测试W>1探测M，全服务计数峰值≤L/M，实际到达边界且第一个超限者未发出；Q有界并全局拒绝 |
| 任务成功/失败/超时释放 | 全终态分支和错误分类 | 分别释放gate、注入协议错误、应用deadline超时；DB/permit/假服务在途回落，释放后新用户和原用户能再次提交 |
| DB已提交入队失败、入队成功响应丢失 | 状态转换和迟到更新 | 注入enqueue前后断连，真实Redis job与DB核对；迟到job不调用模型，Worker先声明则返回已接收；同ID重放不再次入队 |
| 重复投递、超W、旧运行写入 | run条件写、释放owner校验 | 两Worker验证W共享声明；旧job不覆盖新运行；队列过期不执行 |
| SIGTERM/SIGKILL、pending未派发、owner不明 | reconcile选择范围 | 杀死专用API/Worker后确认旧进程退出并收尾，无永久占用；人为暂停owner不得按TTL提前释放；终止后恢复，失败消息不重复 |
| SSE disconnect/reconnect | abort/重连预算 | 重复订阅断开、观察Redis pubsub与PG checked-out/idle事务/连接、HTTP池；任务继续、重连不新增job；断流超预算停止重连 |
| 存储短时不可用及恢复 | fail-closed、重复终态幂等 | 故障时不接纳新工作，不重置每日quota；恢复后有效计数一致，结果可读取 |

容量断言必须结合：响应分类、DB状态时间线、Worker开始/结束、假服务峰值及调用事件。配置L=2却只发一条请求不算证明边界；需barrier维持两条在途、第三条等待/拒绝。MCP失败可能触发现有降级，验证需观察permit释放及随后LLM仍被L约束；不能把纯模型降级算作MCP成功。

### 8. CI、本地和真实主机

CI新增独立有界并发job及必需汇总，建议启动双API、一个Worker（另有短时双Worker防重复场景）、小上限A=3/U=1/W=1/L=2/M=1、少量固定账号；单场景≤30秒，整轮≤10分钟。测试deadline可以缩短但API/Worker一致，报告实际值，实际300/120配置另做定向超时接线测试。全部场景断言确定、不调用真实模型或高德，不用浏览器驱动负载。原浏览器E2E继续主路径/失败/容量反馈烟测。

本地提供 `make verify-concurrency`（同CI正确性）及 `make explore-capacity`（参数化阶梯负载）的实施目标；测试脚本仅用专用配置和合成身份，禁止读取个人.env。先固定A/W/L/M，逐步增加用户/到达率，观察排队、拒绝与资源；再一次调整一个参数。记录P50/P95/P99 API延迟、排队及执行时间，成功率和按原因拒绝率，accepted后终态失败单列，未完成任务不能从分母消失。

每轮报告：代码版本/dirty、OS/架构/CPU/RAM、运行及依赖版本、API/Worker数量、全部上限/超时/池配置、用户数/请求数/到达模式/假服务延迟错误比例、在途峰值、任务结果、延迟与队列统计、CPU/RSS/PG连接和事务/Redis连接内存、开始结束时间、清理结果。CI用JSON/JUnit和脱敏日志，容量探索用可比较JSON/CSV报告，不建监控看板。资源采样不足时明确缺失，不编造数值。

真实内地Linux服务器到位后，先用相同假服务/隔离资源观察本机资源预算；真实供应商连通与有限获邀流量结果由后续服务器验收取得，受既有配额并需用户授权。真实模型延迟、QPS和限流不同，不能把假服务吞吐量换算成线上容量。按排队期限/交互等待目标、CPU/RAM余量、PG/Redis连接、供应商限额选择保守配置；先保持W=1，仅有数据证明可增加时调整，配置下调不杀已有任务但拒绝新增至回落。本change实机容量项保持未完成，工程正确性可独立验收。

## Risks / Trade-offs

- 全局短事务锁成为串行点 → 只保护状态转换，不跨网络或等待；记录锁等待，本次规模无需分片计数。
- 每个外部调用增加两次短DB写 → 换取跨API/Worker统一容量；本地测DB开销后再决定是否需要Redis方案。
- U=1限制同用户多会话同时澄清 → 明确界面“已有操作处理中”，读取不受业务上限影响；作为关键review决策。
- DB/Redis没有分布式事务 → 选择失败收尾而非自动恢复；存在已接收但最终中断，需要显式新操作。
- 进程暂停或DB不可用 → suspect保持容量，确定退出后收尾；保证安全优先于自动可用，不声称任意故障都无须运维。
- 旧客户端缺少操作键 → 按破坏性字段契约同步发布前后端；保留服务端验证，不能匿名生成随机键绕过。
- 未设模型输入/输出硬限额 → 本次约束在途数量与时间，不承诺单请求内存或金额上限；按用户确认保持产品边界。

## Migration Plan

按 tasks 先测试协议/状态，再迁移和准入、完整幂等、执行/外部资源、界面、集成与运行文档。部署采用既有维护窗口，停止旧API/Worker并确认退出，迁移新记录与保护行，再启动一致参数的新版本。历史PLANNING可能是失败/遗留任务，不能直接计为活动；在旧进程已停止后，将确需收尾的遗留运行记录为安全失败/中断，保留原Trip两态。历史重复消息或已完成轮次保留兼容读取，缺少结果缓存的旧ID应拒绝为历史不可重放并引导新操作，不偷偷再次调用模型。

回滚先维护并停止新进程；有活动运行先收尾，确认不再执行后才能回滚业务代码。新增表保留用于诊断，不通过降级删表丢失运行证据。回滚旧后端会失去并发保证，须维持维护状态直至重新验证，不能仅回滚前端后放开无操作键入口。

## Review决策与文档校验

本次推荐决策：①PG短事务运行/permit真值与ARQ执行；②U=1覆盖解析预约（不仅生成），A=4/W=1/L=2/M=1作为探索初值；③稳定操作键与本人状态查询，明确失败新键、未知结果旧键，直接create/retry/旧parse同步升级；④入队歧义选择安全失败/原结果恢复，不自动重生成；⑤未知owner保持占用，确认退出后维护收尾。以上写为完整建议方案供用户确认，不表示已获实施许可。

文档使用已有缓存OpenSpec CLI 1.13.0，不安装依赖。2026-10-14实际执行 `validate concurrency-control-and-verification --json` 返回valid=true、0 ERROR、15 WARNING；`status --change concurrency-control-and-verification` 显示4/4文档齐全，29项实施任务均未勾选，文档相对链接检查无失效。`git diff --check`通过且仅有该change目录新增。实际执行 `--strict --json` 时，strict把中文需求缺英文SHALL/MUST的WARNING提升为失败，按config.yaml忽略该英文lint而不改中文正文。校验只证明文档结构，不证明并发实现或容量测试已通过。上述为方案文档阶段的历史校验记录；后续实施、回归和归档状态见 verification.md。


## 实施后的机制补充

实施使用锁定本地依赖核对ARQ/Uvicorn/SQLAlchemy/Redis/LiteLLM/MCP接线，版本与真实场景记录见 `verification.md`。双层asyncio取消（应用deadline和ARQ timeout）可打断AnyIO shield，因此终态/permit释放使用独立、有期限的清理task并shield等待，再保留原取消语义。

真实PG暂停证明asyncpg command_timeout及close(timeout)不足以约束等待取消确认的完整过程。使用asyncpg公开connection_class扩展，在完整close外加deadline；短数据库操作/事务和认证查询/rollback也有完整deadline，关闭失败invalidate，不将坏连接归还可用池。设施不可确认时返回admission_unavailable并保留原操作ID，不伪造终态或重置配额。

入队确认丢失通过测试入口在真实Redis写入、真实Worker声明running后注入返回故障，未增加生产故障开关；前置入队失败另用本轮Redis暂停验证。两个场景和迟到job均由数据库fence处理，不引入自动补发。
