## Context

本change首先只读检查并编写方案；2026-10-15用户review后明确授权实施，JWT采用条件式人工规则，其余按建议执行。实施仅在隔离工作树与本轮新建容器项目中开展，不操作开发数据。最初不提交和归档；本地验收后用户另行授权归档、分类提交及合并本地main，不推送。实际证据见 [verification.md](verification.md)。动机见 [proposal.md](proposal.md)，行为契约见 [spec.md](specs/single-host-operations-readiness/spec.md)。

### 检查基线与证据口径

- 目录：`/Users/guoyanhao/.codex/worktrees/4cc6/Tripilot`；HEAD：`1066fefe536e9a5722c6c28c955f210e5e3ca6a6`；detached HEAD，无命名分支；检查开始时 `git status --porcelain=v1 --untracked-files=all` 为空。
- 已阅读根目录、backend、frontend 的 AGENTS.md 和 `openspec/config.yaml`，采用中文行为 spec、proposal 四段结构及按依赖排序的 tasks。
- 正式规格依据：`planning-concurrency`、`concurrency-verification`、`end-to-end-observability`、`production-access-safety`、`model-use-limits`，及交付、浏览器、生成与会话相关契约。历史依据包括 2026-10-12 交付基线与浏览器 E2E、2026-10-13 访问安全、2026-10-15 并发控制的已归档文档。
- [单机部署 change](../../reproducible-single-host-deployment/tasks.md) 尚未归档；4.5 的旧生产 release 完整升级、6.3 的干净 Linux 复现及真实服务器阶段未整体完成。[并发验证记录](../2026-10-15-concurrency-control-and-verification/verification.md) 记录了较新源码的本地 Linux 容器辅助验证，但托管 CI 和真实服务器仍待完成。历史记录只说明历史执行情况，本次没有重跑，也不将其当作本 change 的验收。

### 已有能力 / 缺口 / 本次需要补齐

以下路径相对仓库根。表内 `presentation/`、`infrastructure/` 简写补 `backend/src/` 前缀；`persistence/`、`jobs/`、`observability/`、`rate_limits.py`、`model_quota.py` 简写补 `backend/src/infrastructure/` 前缀。给出具体实现入口，避免仅凭背景推断已完成。

| 领域 | 已有能力及位置 | 缺口 | 本次拟补齐 |
|---|---|---|---|
| 部署与版本 | `deploy/compose.production.yml`，`scripts/build-release.py`，`scripts/deploy.py`；不可变镜像、release SHA/source hash/heads 核对、仓库外 0600 runtime | 数据保护只有人工确认标志，没有生成或验证保护点 | 备份身份与更新前检查记录，沿用部署准入 |
| 失败关闭入口 | `scripts/deploy.py:maintenance/migrate/verify_apps_stopped`；维护先于停旧业务，fresh migration、heads 核对、180 秒迁移上限、失败清理和进程锁 | `scripts/tests/test_deploy.py` 多为命令边界替身；缺少真实已有数据的完整更新失败恢复演练 | 真实部署入口＋独立 Compose＋候选启动失败，核对恢复版本 |
| 持久化 | 生产 `postgres_data`、`redis_data`、`proxy_data`、`proxy_config`；PG16.13、Redis7.4.8 AOF/everysec | 卷持久化不等于备份，无保留与恢复工具 | PG逻辑备份；其他状态逐类处理 |
| 开发隔离 | `backend/docker-compose.yml` 为开发 PG16、`pgdata`、initdb，Redis 无持久卷且有宿主端口 | 不适合承载运维演练 | 使用生产 Compose 的本轮 overlay，独立项目/网络/卷/端口 |
| 数据与迁移 | `backend/src/infrastructure/persistence/models.py`；账号、会话/消息、行程/日/项目、额度、操作/运行/permit；`backend/migrations/env.py` 使用 Alembic 事务；当前静态 head `b0c1d2e3f4a5` | 无恢复版本准入和关系验收；事务不能作为所有未来迁移可逆的保证 | 整库快照，配套原 release 和元信息，恢复不跑最新版迁移 |
| API 存活/就绪 | `presentation/routes/health.py`；`/api/v1/health` 固定 ok，内部 ready 用 `infrastructure/readiness.py` 3秒预算做 SQL SELECT 1 与 Redis PING；代理隐藏 ready | ready 不检查迁移、Worker 或供应商，不能证明完整业务可用 | 保留端点，诊断分别报告，不扩大对外信息 |
| Worker 状态 | `infrastructure/jobs/readiness.py`；当前 UUID/PID-start、10秒心跳、30秒TTL，4秒命令；`jobs/worker.py` 启停生命周期 | 心跳证明实例与依赖，不证明队列正在消费；停止容器内 exec 失败也不是完整消费证据 | 运行状态＋心跳＋受控任务由 queued 到 running/终态的演练 |
| 共享容量 | `persistence/planning_operations.py`，`jobs/maintenance.py`；PG短事务、reserved/dispatch_pending/queued/running/suspect，5秒扫描、排队600秒、执行300秒、宽限15秒 | PG故障时终态事务可能无法落库，未知owner保留占用；没有任意重启后全部自动成功的语义 | 故障记录、确认退出、受控reconcile与再次提交验收 |
| 异常回收 | `jobs/reconcile.py`；exact-owner 或 all＋confirmed-stopped，收尾 interrupted、失败消息、释放permit；部署脚本在全部旧API/Worker停止后调用 | 不重放丢失任务；`--owner` 不处理没有owner的等待任务；`--all` 需全部owner退出 | Redis重置/快照恢复采用停全实例后all；不新增调度平台 |
| Redis 用途 | `jobs/queue.py` ARQ；`jobs/progress.py` 快照TTL；`jobs/publisher.py` Pub/Sub；`rate_limits.py` 60秒窗口；Worker心跳 | 队列与PG不是跨存储原子快照；AOF不能证明一致性备份 | 正常重启保留AOF；灾后恢复明确初始化，旧任务人工中断 |
| 安全/额度 | `infrastructure/auth/jwt.py` 签名与期限；账号token_version/is_active和`model_daily_quotas`在PG；`model_quota.py`每次实际请求计数 | 旧快照会回退撤销/停用和当天额度，密钥轮换后旧会话失效 | 恢复前安全核对，按条件式规则人工处理JWT，必要时保持维护等待UTC新日 |
| 日志和指标 | `observability/{tracing,metrics,diagnostics,errors}.py`；可选OTLP、X-Trace-Id、operation/run/owner日志、capacity与结果指标、ARQ参数脱敏 | OTLP默认关闭；INFO级应用转换日志在不同启动器下需实测可见，不能假定已有完整聚合平台；无逐依赖运维汇总 | 安全CLI汇总和有界日志；必要时补应用logger配置，复用埋点 |
| 日志/磁盘运维 | `docs/operations/single-host-deployment.md` 已禁止日常删卷；Compose声明数据卷 | Compose无显式logging轮转，仓库不能证明宿主默认driver；无目录预算/保留清理及恢复runbook | 明确local日志轮转、磁盘命令、保留规则与操作区别 |
| 验证夹具 | `scripts/verify-deployment.py` 有本轮TLS、真实生产入口、网络防护、停DB/Redis/Worker探测与保留卷重建；`scripts/verify-concurrency.py` 和 `backend/tests/concurrency_support/` 有阻塞/失败控制 | 现有dependency_faults主要查ready；无备份恢复、完整运维定位报告与真实更新失败闭环 | 复用夹具和防护，新增专用operations runner，不重跑所有E2E |

## Goals / Non-Goals

交付一个适合当前单机规模的人工运维闭环：明确保护点、在空目标恢复、定位四类故障、在更新失败后恢复明确版本，全部可在本地隔离容器复跑。最低实现以运维脚本、受控后端CLI、小范围容器日志配置和运行文档为主，默认无需业务数据模型、迁移或前端修改。

不建设Kubernetes/高可用/自动故障转移、复杂告警值守、完整任务重调度、生成质量专项、移动认证或密码重置。不引入数据库downgrade、自动回滚、零停机承诺。不修改模型输入、输出、每日1000/5000及UTC日界线策略。实际服务器、公共证书和异机保管不以本地演练替代。

## Decisions

### 1. 选择逻辑备份与人工恢复

比较三种路线：

| 路线 | 取舍 |
|---|---|
| **推荐：pg_dump custom归档＋pg_restore空库＋应用读取** | 当前单库、小规模最少维护负担；可移植、可检验；恢复点为离散快照，不能回到任意时刻 |
| 停库复制整个PG/Redis卷 | 停机更长、跨版本约束更强，易混淆运行文件与一致性快照；不作为本次备份主线 |
| 物理基础备份＋WAL/PITR | 可缩小RPO，但要维护WAL连续性、存储和恢复链；当前收益不足，后续数据规模或RPO变化再评估 |

#### 保护范围与版本

备份一个明确 `POSTGRES_DB` 对应的完整应用库，不按表选择：包括users及密码哈希/token_version/is_active、conversations/messages、trips/days/trip_items、model_daily_quotas、planning_operations/planning_runs/planning_external_permits/guard、alembic_version、序列、约束、索引与扩展定义。`postgres`、`template0/1`不是应用数据，不备份；额外应用库必须显式列入清单后逐库备份，不能假称多库原子快照。

全局角色不在pg_dump内。当前Compose由POSTGRES_USER创建单一应用owner，没有自定义tablespace：备份元信息记录数据库owner、编码、locale/provider、扩展及版本、非默认DB设置、角色属性/成员关系及ACL需求；不得记录口令哈希。恢复时在新实例用合成/新口令重建明确角色，`pg_restore --no-owner --no-privileges`映射到新owner并按元信息重建必要授权。若检查发现额外角色或tablespace，停止并补全显式重建规则，不盲目自动导入`pg_dumpall`全局SQL。

首次固定使用生产PG16.13镜像内的pg_dump/pg_restore，记录镜像digest、server_version与工具版本，恢复目标先用相同PG16.13、同编码/locale/扩展。pg_dump不能备份比其主版本更高的服务器；跨主版本或扩展变更另行演练，不在本次默认支持范围。依据：[PostgreSQL pg_dump](https://www.postgresql.org/docs/16/app-pgdump.html)。

release.json、镜像不可变ID/digest、Git SHA/source hash、Compose/Caddy文件版本、实际alembic heads、PG工具/服务端版本、备份开始/结束UTC、数据库范围、大小、SHA256和安全配置版本标签组成manifest。配置标签用人工非敏感编号，不输出runtime内容或秘密摘要。原release及镜像需单独留存；备份不是镜像分发包。

备份进程与deploy/update/stop共享现有project锁，避免备份期间迁移或切换release；命令只读源库。普通在线备份允许业务写入，pg_dump单库一致性快照包含当时已提交记录；不声称包含结束时所有写入。保护时间保守取dump开始，记录开始/结束窗口。heads前后核对且排除迁移并发；恢复后再次读取备份中的实际head。运维约定同一数据库的所有实例和维护命令均受同一操作协调，绕过锁手工迁移不受保证。

#### 执行与产物状态

拟新增 `scripts/operations.py`：`backup`、`restore`、`verify-backup`、`prune --dry-run`（默认）与显式`prune --apply`、`disk`。参数明确project、仓库外runtime、备份root、release和目标；无默认开发数据库，不shell source env，不展开compose config。使用系统Python标准库和容器内PG工具，不要求宿主安装PG客户端。连接凭据从受限运行环境/临时0600 passfile注入，不进argv、终端、报告或shell历史。

备份root建议 `/srv/tripilot/backups/postgresql`，700；每份命名 `<UTC-YYYYMMDDTHHMMSSZ>-<project>-<sha8>-<随机ID>`。umask077，归档与私有manifest均600；唯一`.partial`目录写入，不覆盖既有文件。过程使用`pg_dump --format=custom --lock-wait-timeout=5s`，归档直接写文件；分别检查dump退出、受控stderr、非零大小、SHA256、`pg_restore --list`和必要目录项、版本/元信息齐全后原子改名，生成`created`标记。当前规模下dump预算300秒、恢复预算600秒，命令超时非零，按实际数据规模实测后再调整；脚本超时需终止并确认本轮dump/restore进程退出，不能只杀Compose客户端。任何失败只保留脱敏原因，不生成成功标记、不改旧备份；定时运行以非零退出及失败记录供服务器上的既定责任人接收，失败接收方式在服务器阶段实测。

`created`只表示产物结构检查通过；校验和及TOC都不能证明全部数据能恢复。`verify-backup`在独立空目标完成全恢复与应用读取后写单独`restore_verified`收据，绑定归档与manifest摘要、验证release/heads、时间和结果，不改归档。截断、校验和不符、缺manifest、缺必要表/版本、完整恢复失败及应用读取不符分别判为损坏、不完整或未通过，不能标为verified。随机损坏校验不是抗篡改保证，仍需权限保护及可信来源。

本地演练只用合成数据。真实备份包含密码哈希、消息及行程等敏感内容，0600不是加密；服务器需受限备份账号/目录、受限Docker权限和加密存储或加密备份介质。向异机传输前加密，解密材料分开保管；未落实保护前不得将真实明文备份放到共享目录。真实runtime/证书不进入自动诊断附件，归档、dump、认证状态、私钥不上传CI artifacts。

#### 频率、保留及恢复目标（待review的建议）

- 每日03:00 Asia/Shanghai备份一次；每次更新或破坏性维护前额外备份。定时器只在真实服务器条件就绪后安装，使用明确时区和与人工操作相同的锁，不在本次本地默认创建cron/systemd任务。
- 每日桶保留最近7个自然日各最新一份；每周桶保留最近4个ISO周各最新一份；每月桶保留最近3个自然月各最新一份，取并集。始终保留最新成功产物和最新restore_verified备份。周/月桶本身不证明已恢复验证，清单显示验证时间；建议每月及重大schema变更后抽取最新备份做隔离恢复。
- 更新保护点显式pin，至少保留到更新验收通过后7天且已有较新的restore_verified备份，由操作者解除pin；未解除不自动过期。新备份失败或没有有效manifest时不运行自动清理。
- **RPO建议24小时**：前提是每日备份成功、可读取且有近期恢复验证。实际丢失上界从所选保护点开始到事故发生计算；过期/失败备份会扩大RPO，脚本报告最新成功及最新verified的年龄，不伪造保证。没有WAL/PITR，无法恢复两份快照之间的任意时刻。
- **RTO建议60分钟**：适用于应用库归档≤1GiB、原镜像/配置/解密材料已经可用、恢复决定已作出的当前单机规模，目标是从开始执行恢复到应用认证/读取并重新开放。演练记录故障发现、人工决定、恢复开始、数据验证和恢复开放各时间及总耗时；检测、等待人工决定、下载制品、异机传输及安全复核可能显著增加事故总恢复时间，单独记录且不能隐藏在“60分钟”外宣中。首次实测后调整目标，不作为SLA；因旧额度/账号状态无法核对而保持维护时，报告未达恢复目标。

清理实现只处理配置root的真实路径下、无symlink、名称与本方案manifest归属吻合的完整备份目录，持project锁，列出候选再apply。拒绝root为`/`、仓库、数据卷挂载目录、非本方案目录、路径穿越及symlink；不递归任意用户路径。不以mtime单独判断归属或过期；partial默认不参与保留，由操作者确认无写入进程后单独按本轮ID清理。保留/清理回归覆盖pin、失败、最后有效备份、边界时区和目录外哨兵。

### 2. 恢复到独立空目标，并固定原应用版本

`restore`只允许本次建立并核对标签的新Compose目标及空库，要求source/target身份明确不同；仅数据库名不同不足以证明安全。核对Docker context、project、PG实例容器/卷ID、目标DB、空schema及恢复root归属，不以字符串前缀代替资源检查。拒绝现有业务表、同实例源库、未知卷和外部共享卷。恢复使用`pg_restore --exit-on-error --single-transaction --no-owner --no-privileges`，不使用`--clean`或`--create`跳到原库；失败保留诊断，目标不可开放，下一次换新空库。依据：[pg_restore](https://www.postgresql.org/docs/16/app-pgrestore.html)。

目标先只起PG与新Redis，无API/Worker自动启动或migration。加载**备份对应release**的迁移核对命令 `src.infrastructure.cli.verify_migrations`，它只核对heads，不升级。不调用`deploy.py deploy`做恢复启动，因为其正常路径会upgrade head并reconcile；恢复runbook先核对并人工reconcile，再显式起匹配应用。未来升级是另一轮独立的更新和备份决策。

本地恢复演练流程：

1. 创建 `tripilot-ops-source-<run>` 和 `tripilot-ops-restore-<run>`，不同网络、卷、loopback端口、合成配置/密钥；采用本轮CA，不申请公共ACME证书。两者资源清单与Docker context入报告；源也不是开发服务。
2. 源用可信账号CLI创建两名可识别测试用户，一名owner和一名越权验证用户；经真实API和假协议完成会话/消息与两日生成行程。记录UUID、可识别合成值、日/项目数量及摘要，数据库核对users→conversation/messages→trip→days→items关系、quota和operation/run终态。只保存无认证值的断言结果。
3. 已完成行程后停止Worker，经API另建一个未完成排队操作，再停止API并核对全部源应用退出，避免扫描或消费改变夹具。此时生成整库备份，确认排队操作在保护点内；再用本轮受控夹具在源新增一个“备份后”标记，证明恢复点不等于当前源。源标记始终保留，证明恢复未覆盖源；该标记仅作恢复点断言，不伪造业务主路径数据。
4. 恢复空目标；先核对记录与所有关联、唯一约束/FK、token_version/is_active、已用quota、实际head和原release一致，排队操作仍与备份一致。不能用“总表行数相同”替代关键值和关系断言。
5. 目标从未连接源网络，旧源owner无法接触目标DB；确认目标API/Worker均未运行，以**原release**一次性容器执行`jobs.reconcile --all --confirmed-stopped`，只使备份中的未完成工作interrupted、释放permit并写一次失败消息；完成结果、账号和quota保持原值。这个受控变化单独列出，不能混同于字节级备份恢复。
6. 显式启动原版本API/前端，以新Redis正常限流，经真实HTTPS登录读取恢复后的会话、消息、行程与日程，另一个账号不能读取owner资源。刷新/重新进入读取不触发LLM/MCP调用，恢复点后标记在目标不存在而在源存在。随后起Worker，以新ID发一次假服务规划确认可消费；不补发旧任务。
7. 写restore_verified收据和阶段耗时；两项目停止、删除本轮容器/网络，仅按资源清单删除本轮测试卷，保留脱敏报告。失败、取消也执行同样有界清理；无法确认清理的资源列为待人工处理，不能报告全通过。

恢复历史真实备份还需核对保护点后账号开通/停用、退出和token_version变更。按已确认的条件式规则，由操作者手动决策：密钥安全且能可靠核对恢复点后的会话吊销和账号状态时，先补齐状态并保留原JWT；密钥泄露或无法可靠核对安全变化时，人工轮换JWT，所有旧access/refresh及同密钥签发的重置凭据失效。脚本不得自动轮换真实密钥或修改真实账号安全状态。未知的停用变化不能靠换JWT解决，必须人工补核，未明确前保持维护。已丢失的后续账号/行程/修改/删除不能自动推导回来；旧快照可能使已删内容再次可见，应列入恢复影响。

同日旧快照中的quota可能少于真实已用量，备份恢复不能宣称保留事故时的最新计数；不因恢复退还调用或改变1000/5000。优先从可信保留记录核对；没有可靠证据时保持维护到下一UTC日并完成账号复核后开放，明确因此可能超出RTO。实现不新增额度重置接口、计费平台或模型策略。

### 3. Redis、证书与私有配置

| 状态 | 实际用途 | 丢失影响 | 本次恢复策略 |
|---|---|---|---|
| ARQ `arq:queue`、job/retry/result/in-progress键 | 等待/执行锁、参数（含规划上下文）、短期结果；worker keep_result=60 | 等待任务可能丢失；已执行但PG终态未知需定位；不能从PG完整重建原context | 普通重启保留redis_data/AOF；灾后或PG历史恢复使用新空Redis，不重放旧队列 |
| `trip:*:progress:{run,latest}` / PubSub progress/status | 活跃快照TTL2小时，终态1小时，实时通知 | 历史进度/订阅丢失；PG已保存行程/终态仍可读取；现有订阅可能需重新进入 | 重新初始化，按PG终态恢复呈现，不重建每个进度事件 |
| `tripilot:rate:*` | 登录IP/邮箱-IP及模型入口用户/IP 60秒窗口 | 重置短期频率计数，不能作为常态绕过保护 | 维护期间重置，重新开放后重新计数；PG每日quota不重置 |
| `tripilot:worker:ready:*` | 当前实例短期心跳 | 不再证明旧实例就绪 | 新Worker按当前UUID/PID重新生成 |
| PG中的operation/run/permit与quota | **并非Redis缓存**，共享容量、幂等回复、每日额度事实 | PG历史回退也回退状态，仍须保守收尾与安全核对 | 全库恢复，按退出证据reconcile，不用清Redis释放容量 |

当前没有发现独立的长期业务缓存或Redis认证会话库，不虚构额外备份范围。Redis AOF everysec是运行持久化，可能丢失最近写入，并且与PG不构成共同事务；不复制正在运行的Redis文件冒充备份，也不把RDB/AOF恢复当任务一致性保证。依据：[Redis persistence](https://redis.io/docs/latest/operate/oss_and_stack/management/persistence/)。

**采用允许丢弃等待任务、明确人工中断收尾的建议**：仅在已确认丢失或选择灾后初始化时执行，先维护、停止并核对全部API/Worker及项目外owner退出，再使用all reconcile覆盖无owner的queued/dispatch_pending；确认PG终态、一次失败消息、active/suspect与permit回落后启动新Redis/应用。Redis暂时停机后AOF仍在时优先原卷启动，不默认清队列。未知owner不能仅因心跳/TTL超时回收；暂停的Worker需先终止并证明退出。清理残留ARQ载荷复用maintenance，终态旧job即使迟到也不得重新执行。不承诺自动重试、exactly-once外部供应商执行或所有历史任务成功。

`proxy_data:/data`保存证书、私钥及ACME账号，`proxy_config:/config`保存代理状态与resume配置。正常停止/recreate保留两卷。更新前若需要完整状态保护，在维护入口已生效、应用停止、代理优雅停止后，受控导出这两个静止卷到单独600归档（含权限与版本），随后仍以维护启动；不要热拷贝正在变化的代理目录。此操作有维护窗口，私钥归档按秘密处理，本地只验证合成证书。

无可用代理备份时可根据版本化Caddyfile与域名/DNS重新签发证书，依赖公共CA网络、速率限制及接入条件；不保证即时恢复。恢复proxy_config可能恢复旧active状态，恢复后**先显式加载维护配置并核对503，再接入任何应用**，不得让`--resume`绕过准入。运行文件由授权操作者另存受限加密副本，记录非敏感配置版本和重建清单；真正的LLM/MCP/DB密钥不放入PG manifest。丢失时重新配置/轮换，由提供方处理失效凭据；未恢复前不开放业务。JWT保管与历史恢复的会话影响见上节。

### 4. 复用健康检查，增加受控逐层诊断

不新增HTTP端点。保留公开liveness和代理隐藏的ready、当前Worker readiness；ready=200只表示SQL/Redis探测成功，不表示schema正确、Worker消费或供应商可用。`pg_isready`只作PG进程接受连接的信号，实际SQL另查；Redis PING与队列消费同样分开。

拟新增 `backend/src/infrastructure/cli/diagnose.py`（受信任运维容器执行）和 `operations.py diagnose`封装：

- 宿主封装输出本project的服务state/health/exit_code与Compose image；实际镜像ID、RestartCount及安全project/service label通过runbook限定字段的受控inspect补充核对。不输出完整inspect、容器env、mount宿主秘密路径或展开配置。
- 后端部分分别在3秒预算内执行PG SELECT 1、Redis PING，迁移核对10秒；输出固定component/status/reason/elapsed字段而非driver错误、URL、SQL或堆栈。PG失败时跳过依赖PG的容量/head读取并标为unknown，不能填零。
- Worker容器运行状态和当前实例readiness分开报告；深诊断读取安全snapshot active/reserved/queued/running/suspect/model/mcp及指定operation/run/owner的状态/期限（不返回response正文、fingerprint、用户ID或任务context）。受控诊断不做reconcile、写标记或真实业务提交。
- `consumer`只在演练或操作者明确触发的假服务任务已观察到queued→running/终态时标verified，心跳仅标instance_ready。普通诊断显示消费能力not_verified，不靠synthetic付费任务探测。
- 默认外部模型/MCP为not_checked。可选DNS/TLS诊断只报告连通/证书及耗时，不发送模型请求、不带密钥查询URL或调用地图工具；DNS/TLS成功不表示协议/授权/模型可用。实际供应商认证和业务连通继续属于后续有授权服务器验收；本次只在默认拒绝外网的假服务环境验证协议。
- 总诊断命令30秒预算，子探测独立有界，一个失败仍尽量报告其他独立组件，整体依赖失败退出非零。`not_checked/not_verified`明确不算完整业务验证通过。输出不包含内部主机/IP拓扑，不暴露到公共代理。

已有OTLP traces/metrics按启用状态复用，生产Compose不默认增加Jaeger/Prometheus/Grafana。定位可使用operation_id→run_id→owner与`planning.transition/capacity/maintenance_unavailable`，有X-Trace-Id时再关联trace；OTLP关闭时不能要求报告存在trace。实施先在实际API/ARQ启动器确认INFO日志可见，必要时仅补安全的应用logger级别/handler，不打印ARQ参数、prompt、SQL参数或用户内容。现有指标全局快照取单一采样或max，不相加。

Compose的unhealthy本身不应触发额外重启控制器；不新增autoheal。已有`unless-stopped`对进程退出仍可能重启，遇启动反复失败先维护并人工stop故障服务，记录RestartCount和退出原因，修复后有界启动。演练中依赖失败保持进程可诊断，不使用反复重建/无限`up --wait`掩盖问题。原生ARQ对Redis断连的具体重连/退出行为由实际锁定版本观测，不预先承诺自愈。

### 5. 有代表性的故障演练

以下均在本轮专属Compose中执行，注入前保存完成行程、账号和quota基线。统一命令预算：HTTP探测≤5秒、状态断言≤15秒；依赖恢复`up --wait`≤120秒；每个用例≤180秒，正常Worker停止可另允许310秒。仅本地override将排队/生成/模型期限缩至30/20/5秒（parse15秒，scan1秒，cleanup grace3秒），不改生产默认、不改MCP既有常量；MCP连接/list为10秒、工具调用为30秒（`llm/mcp_bridge.py`）。D5在连接/list阶段注入，以固定10秒边界观察降级，不用工具调用30秒与本轮20秒生成期限竞争制造不确定结果。出站/协议审计不可用也判失败。故障期读不到记录时记unknown，不能断言数据丢失或占用已释放。

| 演练 | 注入方式 | 预期用户行为与状态 | 可观察信号与定位步骤 | 解除、恢复与清理 |
|---|---|---|---|---|
| D1 PostgreSQL不可用 | 只停止source项目db，≤30秒；如需复用暂停测试只暂停本轮已核对ID | health仍200，ready503；本人operation读取/规划准入503 admission_unavailable，受保护读取无法完成，不能以错误页当成功；停止前已有结果不被删除 | 先liveness→ready→逐项SQL/Redis；PG fail、Redis独立可用；容量unknown；按原operation ID查结果，不盲建新ID | finally启动原卷db，120秒内ready恢复；读取已有行程/额度不变，再用新ID假任务完成。无法提交终态的owner残留先全停确认退出后reconcile，再提交；不承诺原请求成功 |
| D2 Redis不可用 | 只停止本轮redis，不删卷；提前用假服务阻塞一项生成，固定注入时点 | ready503、Worker检查失败；新登录/模型受保护入口按限流设施失败503，不静默放行；SSE可能断流，PG已存终态可查询；故障前任务可失败或结果待核对 | PG SELECT1成功、Redis fail；对比操作持久状态、队列派发和容量；SSE断开不等于任务取消，不读取队列参数 | finally原redis_data启动，120秒内依赖恢复；查每个原ID实际状态，必要停owner并reconcile；额度不重置，刷新读旧行程，新ID成功。另在恢复专项R2演练新空Redis，不在本用例隐式FLUSHALL |
| D3 Worker停止而API运行 | 在无执行任务时优雅停止本轮worker，随后从API接纳一项queued任务 | health与ready均200；可读已存行程；任务排队且受A/U约束，超过本轮30秒队列期限后timed_out，一次失败消息，不无限等待 | 容器stopped、无当前消费证据，ARQ队列数量与PG queued/deadline、API maintenance终态；worker心跳失效与实际停止状态并列 | 先等待队列超时并核对active释放，再启动worker；迟到旧job不能新增模型调用。新ID任务可从queued到running和成功；finally确保worker恢复，不能把自动续跑作为断言 |
| D4 假LLM超时/失败 | 严格协议服务在Worker生成阶段阻塞模型至5秒期限，另一个子例返回确定5xx；API解析先成功 | 已接纳操作明确timeout/failed，Trip保持PLANNING，单条GENERATION_FAILED，UI退出等待；已扣quota不退回，L/W/A结束后回落 | health/ready可仍200；按operation/run和可用trace查llm_timeout/llm_provider、调用开始结束、PG终态/permit；不把数据依赖正常当供应商正常 | finally复位假服务控制并确认服务端在途结束；刷新仍见失败，显式新ID成功，旧ID查询/重放不重复生成 |
| D5 假MCP超时/失败 | 严格假MCP初始化/list阶段阻塞超过现有10秒或返回协议允许的确定失败 | 保留现有纯模型降级；可由有效假LLM完成，但不要求所有MCP故障都使Trip失败；不能把降级记为MCP正常 | 依赖ready正常；MCP安全日志/错误类型、假服务失败及降级记录，确认MCP permit与实际连接关闭；LLM调用仍计quota | finally复位控制，确认会话和M占用回落；新任务实际成功使用假MCP工具。业务成功不能掩盖协议违规或意外出站 |

R2属于数据恢复演练的一个子场景：本轮维护、全停API/Worker并确认退出，在源PG含queued与异常owner记录时切换到全新本轮Redis卷，执行all reconcile；断言interrupted、一次失败消息、active/suspect/model/mcp为0、已完成行程及quota不变，重新登录和新假任务成功。旧Redis卷保留至本轮清理，不能覆盖真实卷或从运行文件复制。它证明的是明确放弃并收尾，不能声称队列已恢复。

每个场景报告保存注入前/中/后状态、预期与实际断言、资源身份、故障解除与清理结果、耗时和能力边界。健康检查重复执行时断言假服务调用数不增，且对外响应只有安全状态；读取恢复数据的阶段也要求调用数不增。失败时保存脱敏有界日志而非所有容器完整配置。

### 6. 更新失败：复用实际部署门槛

更新前checklist由 `operations.py` 读取安全元信息形成记录：当前/候选release、API/Worker/frontend实际image ID、Git/source labels、PG实际heads与两个release期望heads、非敏感配置版本及runtime权限、可用空间、最新保护点ID/年龄/验证状态/归档可读性、旧镜像可加载、恢复操作者。停止新写入后再生成并pin更新前备份，所选更新保护点须完成空目标恢复和应用读取验证，不能仅凭created标记确认可用；受控维护期间备份、验证与update串行协调同project锁，验证辅助目标用自己的锁。不把`--data-protection-confirmed`当备份生成或验证。

正常更新继续复用 `scripts/deploy.py update`：维护生效→旧应用有界停止并核对→启动数据依赖→本轮迁移→heads核对→确认旧owner收尾→候选应用就绪→HTTPS检查→开放。现有迁移180秒、服务就绪120秒、停止310秒上限沿用。迁移失败不能启动新业务，候选部分启动失败仍保持代理维护，操作者停止候选API/Worker/frontend并核对退出，再判断恢复，不能依靠restart循环。

| 数据状态 | 可接受操作 | 必须核对的边界 |
|---|---|---|
| 迁移未执行，或失败且已确认全部回滚，实际head等于旧版本，schema/数据仍兼容 | 恢复旧runtime的非敏感制品指向和旧release，走原部署检查 | 旧镜像可用、配置匹配、实际schema/约束与兼容性记录；不能只看head假定所有DDL未发生 |
| 迁移已成功但旧代码兼容 | 只有旧release的heads验证也允许该状态时才能走原入口 | 当前入口要求精确heads；即使理论向后兼容但heads不同，也不能直接用旧deploy放行。本次不增加强制跳过或篡改alembic_version；优先同schema修复前进 |
| 不兼容迁移或部分生效/状态不明 | 保持维护，人工选择修复前进或隔离恢复旧保护点 | 不能仅换镜像；不运行alembic downgrade，不凭迁移号推断数据未改变 |
| 选择恢复旧保护点 | 先在新空目标恢复原release、关系与应用读取验证，原故障卷保留；人工确认数据损失后切换连接/新项目，最后开放 | 从保护点到维护生效期间所有新增/修改/删除、账号安全状态和quota可能丢失，证书/私有配置另处置；重新开放前JWT/账号/额度审查 |

Alembic当前事务结构降低部分失败风险，但未来非事务DDL、外部副作用等不由head证明可回滚。仅回退镜像不会逆转schema或恢复数据。需要恢复备份时操作者明确记录选择的保护点、丢失时间窗口、影响数据范围、账户/额度处理及恢复责任人；没有该决定不切换新目标。保留失败数据库用于核对，不自动覆盖、删卷或合并两边数据。

**至少一次真实、可控的更新失败U1**：

1. 独立项目运行干净release A，按R1准备已生成数据、quota、实际heads和可读取保护点，pin。记录配置A。这里的A是本轮明确制品，不冒充仓库尚未验证的旧生产release。
2. 候选配置B使用同一明确制品和schema，但本轮overlay将Worker启动命令替换为固定非零退出；migrate、配置、身份与HTTPS校验仍真实运行。这是“候选应用启动失败”更新演练，不能记成跨版本迁移升级验证。未来有真实旧release再额外补跨版本演练。
3. 实际调用部署入口update。因为当前脚本固定生产Compose路径，使用**测试专用Docker调用适配器**：仅对本轮明确project的真实`docker compose`调用追加本轮TLS/网络/故障overlay，其余调用直接真实执行并检查project；拒绝未归属操作。不mock退出、健康或数据库结果，不改生产配置以支持fake，不绕过release/heads/数据保护/维护检查。adapter有命令转发和越界拒绝回归。
4. 等待候选启动失败（≤120秒＋命令清理余量），断言update非零、无`update: complete`、代理持续503、未激活业务路由；PG中原账号、会话/行程、quota和heads保持，部分候选实例停止并确认退出。迁移无变更，旧heads精确相同，因此允许恢复A。
5. 移除本轮故障overlay，恢复配置A和同一release，以真实deploy/update入口重新核对并启动；实际HTTPS登录读同一行程，Worker新假任务完成，image IDs与heads匹配A。pin按策略保留；保存前后版本、迁移、数据和恢复证据。单个U1运行上限900秒，恢复尝试一次；失败保持维护并报告人工处置，不能无限重试至绿。

迁移失败、heads不符、旧成功migrate容器不能放行及激活后smoke失败继续用已有 `scripts/tests/test_deploy.py` 定向回归；本次不为增加演练数量重复实现所有负向路径。若未来实际修改迁移机制，再执行相应真实迁移故障演练。

### 7. 日志轮转、磁盘和安全操作

实施拟在生产Compose所有服务（含proxy/frontend/API/Worker/db/redis/migrate）显式配置Docker `local` driver，`max-size: "10m"`、`max-file: "3"`，作为当前小规模建议，每容器约30MiB基础轮转预算，另有压缩/活跃文件开销。复用 `docker compose logs --tail 200 --since 10m`，不直接读写Docker内部日志文件；新配置须recreate容器才生效，已有未轮转日志不能假称已受控。依据：[Docker local logging driver](https://docs.docker.com/engine/logging/drivers/local/)。不引入日志平台；Docker容器日志轮转不控制备份、PG WAL、Redis AOF或构建缓存。

运行文档拟使用下列目录清单，具体主机路径在服务器准备时确认：

| 内容 | 位置/归属 | 操作边界 |
|---|---|---|
| PG数据 | `${project}_postgres_data` | 全部持久化记录；不能日常删除，不从运行目录热拷贝 |
| Redis AOF | `${project}_redis_data` | 正常重启保留；灾后初始化有任务/限流损失，显式维护决定 |
| Caddy数据/配置 | `${project}_proxy_data` / `${project}_proxy_config` | 私钥与resume状态，重建证书依赖CA，恢复先维护 |
| PG备份 | `/srv/tripilot/backups/postgresql` | 本方案manifest与桶策略管理；不与PG卷放同目录 |
| 私有恢复材料 | `/srv/tripilot/private`及授权加密介质 | 700/600，权限与解密材料需实机确认，不进报告 |
| 发布制品 | `/srv/tripilot/releases/<版本>` | 保留当前、上一可恢复版本及所有pin保护点对应制品，移除前核对引用 |
| 本地演练 | 临时700目录、`test-results/operations/<run-id>` | 私有材料与脱敏报告分开；只清理本轮标签资源 |

磁盘检查由`operations.py disk`读取指定备份文件系统的statvfs及有界`docker system df`，只统计已核对的归档大小，报告可用字节/inode与备份大小，不递归扫主机私有目录。建议80%预警、90%停止非必要更新和新备份尝试；同时备份开始至少留 `max(2×最新归档大小, 1GiB)`空间，首份按源库大小估算并记录估算，不保证压缩率。运行中ENOSPC仍非零并保留旧备份，不能只靠预检保证足够。PG/Redis增长需实际检查卷所在文件系统，不只看备份目录。

安全操作在runbook给出明确project/runtime/Compose文件的命令、预期状态、超时和停止条件：

- 业务维护停止复用`deploy.py stop`，Worker宽限与任务期限一致，确认停止后保留全部卷；Docker/主机重启后先核对版本、heads、数据依赖与Worker，必要时维护收尾，再开放。
- 单服务restart不删除容器/卷；不绕过部署方式更新镜像。依赖故障先定位，不循环restart。容器recreate和`compose down`（不带卷删除参数）会删除容器/网络但保留命名卷；重新以相同project/卷启动，需核对labels和mount，改project会创建新卷并看起来像“空数据”。
- 删除镜像不会删除卷，但可能失去可恢复旧制品；仅人工删除已证明不被当前/回退/保护点引用的具体image ID。全局prune可能误清其他项目，不能代替本方案清理。
- 删除数据卷会删除数据库/队列/证书，完全不同于删容器或镜像。禁止把`down -v`、`docker volume prune`、`docker system prune --volumes`作为日常清理/修复建议。唯一测试卷清理在本轮终结时，逐个核对创建记录、ID和labels后显式删除；不能按前缀批量扫全主机卷。

## Verification and acceptance

拟新增 `scripts/verify-operations.py`，复用现有TLS、协议假服务与网络防护；`--suite recovery|faults|update|all`供本地按需运行，不将全部恢复/故障演练加入每次push。所有运行使用合成秘密、从清理过的环境启动、不读取本机`.env`，依赖下载/镜像准备在业务隔离前完成。新的source/restore项目不与开发网络相连，随机loopback端口、独立网络和卷，禁止external卷；默认拒绝所有未允许出站，DNS/防火墙/协议违规即使被业务捕获也使整轮失败。CA只在本轮容器生效，不改宿主信任库，不反复申请公共ACME证书。

| 层次 | 检查内容 | 完成与失败口径 |
|---|---|---|
| CI小规模确定性检查 | 备份manifest/失败/权限/安全目标/清理路径单元回归；本地合成PG微型归档恢复关系和head；诊断脱敏/超时；复用部署门槛定向回归；Compose日志静态契约 | 加入已有backend/deployment相关job，无新全栈构建job；新增检查≤5分钟、有界，无整套故障和浏览器重复；失败传播现有汇总，仅脱敏报告上传7天 |
| 本地按需恢复R1/R2/R3 | 完整账号/会话/行程/关联/额度/操作备份→空目标→原应用读取；Redis丢失中断收尾；损坏/非空目标负向检查 | R1≤600秒、R2/R3≤180秒（镜像准备另记），实际记录RPO/RTO；任何关键值或归属不符失败，不能仅看命令退出 |
| 本地按需故障D1–D5 | 上节五项，外部LLM含失败/超时两个子例 | 每项有明确注入、定位、解除、新任务、旧任务结论及清理，达到期限退出；不承诺所有旧任务成功 |
| 本地按需更新U1 | 有数据保护点，真实update启动失败，维护、数据和版本核对，再恢复A | ≤900秒；非零失败结果被正确识别，恢复后真实登录/读取/新假任务通过；未取得跨版本制品升级证据就明确标缺失 |
| 真实服务器待验证 | 定时、目录/权限/加密/磁盘、备份可读/异机取回、实际RPO/RTO、证书与运维账号 | 本地结果不能勾选；无服务器时本change本地工程范围可验收，实机项始终列待验证 |

整轮`all`建议上限30分钟（预构建制品除外），单命令及cleanup分别有界，取消/超时先解除本轮注入，再停应用与辅助namespace，清理本轮创建记录中的容器/网络/测试卷。清理单独120秒预算，失败报告资源ID及下一步人工方法；SIGKILL无法执行finally，凭run-id资源账本人工复核，不自动扫全宿主。报告字段为run-id、suite/scenario、开始/结束、平台/版本、预期/实际、阶段耗时、资源归属、网络审计和cleanup结果；不含.env、dump、SQL正文、storage state或私钥。

最初文档阶段只做OpenSpec与文档一致性校验；用户确认后进入实施。实施阶段按实际风险执行定向脚本/CLI/Compose检查及选定本地三类演练；若未改业务不机械重跑所有前后端测试、容量探索、浏览器E2E或真实供应商调用。涉及diagnostics/启动日志时才执行相关后端安全回归；变更部署门槛时才补对应集成路径。所有未执行验证明确列出。

## Risks / Trade-offs

- [同机备份随主机/磁盘损毁一起丢失] → 只声明恢复流程已验证；真实使用前落实至少一个异机副本，不称已具备灾难恢复。
- [最低成本异机后续] → 优先使用已有另一台可信电脑/NAS/服务器，成功备份后每日通过SSH/scp或rsync传输**加密包**，异机目录受限，保留最近7日及最新verified，核对hash和取回解密；加密私钥/恢复口令与服务器分开保管，断网介质可作第二选择并记录实际离机频率。异机复制/取回未实测前RPO只适用于本机；不默认购买云服务或配置账号。
- [在线PG快照无法与Redis形成系统一致点] → 新Redis＋退出确认＋interrupted，承认丢失等待任务与进度，不恢复旧执行锁。
- [恢复旧数据复活账号/已删内容或少记quota] → 条件式人工JWT决策、核对保护点后的安全变化，无法确定时保持维护；报告实际停机和数据损失。
- [只查心跳误报消费能力或只查TOC误报备份可恢复] → instance_ready与consumer_verified分开，created与restore_verified分开，应用读取是必要验收。
- [运维脚本误触开发或其他项目] → 所有破坏性路径均验证精确资源身份、空目标/本轮账本、目录真实路径，负向测试先于实现开放。
- [日志轮转损失较老定位材料] → 更新/事故时先导出必要脱敏有界日志到受限报告，按需要人工保留；不扩大为集中日志平台。

## Migration Plan

实施顺序见 [tasks.md](tasks.md)：先锁定review取舍与隔离防护，再PG备份恢复，补其他状态与诊断，完成故障和更新失败闭环，最后日志磁盘/runbook与分层证据。实施的容器日志修改在维护窗口recreate后才生效；无需预设应用DB迁移。若实现发现必须改变任务恢复、业务契约或增加schema，先更新方案供review，不在实施中默默扩范围。

真实服务器后续单独准备：选定路径/磁盘与加密、运维和备份权限、Docker权限、时区/定时任务并发锁、失败通知接收者、异机目的地与密钥托管、旧制品保留、恢复演练窗口及责任人。定时执行至少观察一次成功和一次受控失败反馈，取回异机备份在空环境恢复，通过实际应用读取，再测真实数据规模耗时；本地证据不能替代。

## Review decisions

2026-10-15用户已确认按下列建议实施，JWT采用条件式人工决策；以下取舍已确认，实现与验证状态以tasks及verification为准：

1. PG逻辑备份＋原版本空目标恢复；每日03:00 Asia/Shanghai、7日/4周/3月并集保留、更新前pin、每月及大schema变化后恢复抽验。
2. RPO24小时、就绪材料下执行恢复RTO60分钟作为待测目标，接受人工决策、安全复核和无异机副本带来的实际边界。
3. Redis灾后允许丢弃等待任务，确认全体旧owner退出后将残留中断并由用户显式重试；不做自动补发。
4. 历史恢复按条件式规则人工决定JWT：安全变化可核对则补齐并保留；密钥泄露或不可核对则人工轮换；无法可靠核对同日quota时保持维护到下一UTC日。
5. 以本地R1/R2/R3、D1–D5、U1为此次工程验收；U1先验证同一release的候选启动失败，真实旧制品跨版本升级及真实服务器/异机验证分别保留待完成。

真实服务器路径、定时失败接收方式及已有异机设备可在资源就绪时选定，均不作为采购或云接入授权。本地实现完成也不意味着这些待验证项完成。

## 首次文档阶段校验记录（历史）

2026-10-15：使用既有Node24.12.0与OpenSpec1.10.0校验本change，`validate single-host-operations-readiness --json`为valid=true、0 ERROR，9条中文需求的英文SHALL/MUST警告按项目配置保留。`status --change single-host-operations-readiness --json`识别proposal/specs/design/tasks四类材料齐全；此状态仅代表规划材料完整，不代表实施完成。新增五个文件的空白检查、七处本地文档链接及任务状态核对通过，34项实施任务均未勾选。本轮没有执行应用测试或容器演练，改动仅在本change目录，等待用户review。


## 实施差异与本地验证约束

- 保持正式工具90%磁盘停止阈值；本机合成演练显式允许高使用率，但仍执行至少1GiB/估算空间与inode硬下限，manifest记录例外。没有清理其他项目。
- 诊断只exec已有API/Worker容器，不为检查启动新业务进程；PG未知状态不填零，Worker心跳与消费验证分开。外部模型/MCP默认not_checked。
- 实测发现Uvicorn/ARQ没有输出现有规划INFO日志，故仅为规划转换和maintenance两个logger增加幂等、安全stderr输出；不全局启用第三方INFO，不增加新平台。
- 未提交源码不能冒充干净release。实际部署更新演练使用干净基线1066fef制品，新诊断及日志模块以只读测试mount验证，报告记录其hash；镜像基础应用未被改写为“已提交实现”。前端临时下载缓存及低并发配方仅用于本地制品准备，差异记录在release清单，不能称默认构建已通过。
- R3补充合成JWT保留/显式轮换、静止代理卷导出到私有目录并恢复到新卷、恢复active resume状态仍先维护503的检查；不导出真实材料，不申请公共ACME证书。
- CI微型恢复只验证数据库关联与head，不生成应用读取收据；完整R1才验证应用读取。测试取消/超时、缺场景或网络审计缺失均不能通过，cleanup先验证全部账本资源归属再一起停止容器，避免清理依赖时触发其余进程重启。

MCP超时的实测边界：本地job预算缩短为20秒，初始化10秒超时后SDK清理可能占用余下预算，最终timed_out且容量释放；不能把记录了“降级”日志等同于已成功完成降级。D5分为立即初始化失败（验证实际纯模型成功）及初始化超时（验证有限终态、单次失败消息与释放），解除后分别验证新工具调用。不为此修改现有MCP/模型策略。

严格假服务的降级许可基于已观察到的受控MCP故障或模型工具模式故障/阻塞，不因仅配置故障就放行；固定请求参数与未声明故障仍校验。D4同时让工具与纯模型模式失败；D2只断言新付费请求被拒绝，原在途生成可继续降级，其终态单独记录。
