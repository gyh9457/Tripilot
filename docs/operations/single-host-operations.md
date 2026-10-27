# 单机备份、恢复与故障处理

本说明衔接[单机部署](single-host-deployment.md)。使用原部署方式和受限运维命令，不引入自动回滚、数据库降级或任务自动补发。执行者必须有本项目的 Docker 权限；该权限等同较高宿主权限。当前本地演练与真实服务器验证的实际状态见[本次验证记录](../../openspec/changes/archive/2026-10-15-single-host-operations-readiness/verification.md)。

## 版本与私有输入

在匹配版本的 checkout 执行。需要系统 Python3.10+、Docker/Compose，以及 `build-release.py` 生成的干净 `release.json` 和对应不可变镜像。PG客户端在固定PG16.14镜像内运行，宿主不安装PG客户端。API/Worker/migrate必须使用同一后端制品。

```bash
export TRIPILOT_PROJECT=tripilot-production
export TRIPILOT_RUNTIME_FILE=/srv/tripilot/private/runtime.env
export CURRENT_RELEASE=/srv/tripilot/releases/原始不可变版本/release.json
export TRIPILOT_CONFIG_ID=runtime-20261015-01
umask 077
dc() {
  docker compose --project-name "$TRIPILOT_PROJECT" --env-file "$TRIPILOT_RUNTIME_FILE" \
    -f deploy/compose.production.yml "$@"
}
ops() {
  python3 scripts/operations.py "$@" \
    --project "$TRIPILOT_PROJECT" --runtime "$TRIPILOT_RUNTIME_FILE" \
    --release "$CURRENT_RELEASE"
}
```

运行文件必须在仓库外、0600，父目录建议0700，路径不得经过符号链接。命令不会shell source运行文件。不使用 `cat runtime.env`、`env`、`set -x`、展开的Compose config、完整inspect或带密码的命令行。版本、配置编号、head和资源ID可以记录；密码、Cookie、用户正文、dump、私钥和认证状态不进报告。

## 备份范围和保护点

PG备份包含一个明确应用库的全部schema/data/序列/约束/索引：账号与安全状态、会话消息、行程日程项目、每日额度、操作运行与permit和alembic_version。`postgres/template0/template1`不在应用范围。当前自动支持单一owner、默认授权、无自定义tablespace/DB设置的生产基线；发现额外角色/授权/设置时拒绝，需先明确重建规则。不导出口令哈希型全局角色SQL。

manifest记录原release、实际heads、PG/工具/image版本、角色与locale/扩展元信息、备份窗口、大小和SHA256。恢复先用同PG16.14、同编码/locale/扩展及原应用版本；跨PG主版本不属于已验证路径。

```bash
# 300秒dump预算；每次使用独立目录名，不覆盖旧文件。
ops backup --root /srv/tripilot/backups/postgresql
ops disk --root /srv/tripilot/backups/postgresql
```

预期backup输出`state=created`和唯一目录；PG数据不会被修改。dump失败、超时、ENOSPC、校验不符均非零，不产生成功标记。`.partial`不能恢复或充当保护点；先核对本project的`*-ops-*`操作容器已退出，再由操作者按精确ID处理本次partial，禁止扫目录批量删除。普通SIGTERM/取消会停止并确认本轮oneoff；SIGKILL或Docker失联可能需要人工收尾，失败状态不表示已回滚。

`created`只表示归档结构、checksum和元信息通过。**`restore_verified`还要求在独立空目标完整恢复、核对关系、认证读取、访问隔离及读取零外部调用**。不凭文件存在、TOC或命令退出判定可恢复。

备份目录0700，归档/元信息0600；权限限制不是加密。真实数据需受限账号和加密存储/介质，向异机传输前加密，密钥与备份分开保管。备份脚本不复制真实runtime或证书私钥进归档/诊断。

## 频率、保留与空间

建议每日03:00 Asia/Shanghai一次，每次更新前额外备份并隔离验证。定时器尚需在真实服务器安装、设置时区/失败接收者并实测；脚本非零退出和失败记录应送到指定责任人，不假定已有通知平台。备份、更新和停止共用project锁，禁止绕过锁手工迁移。

保留最近7个自然日各最新、4个ISO周各最新、3个自然月各最新的并集，并始终保留最新成功、最新恢复验证及所有pin。更新保护点显式验收后至少7天且已有更新的verified备份才可人工解除pin。

```bash
ops prune --root /srv/tripilot/backups/postgresql --dry-run
# 核对candidates后执行同一命令；只作用于本方案管理的平面文件。
ops prune --root /srv/tripilot/backups/postgresql --apply
```

未知目录/partial不自动清理，符号链接和身份不明的完整备份拒绝清理。没有有效备份、新备份失败时不以清理旧保护点补救。pin默认无限保留，不能通过旧pin创建时间推断更新已验收。

`disk`报告可用字节/inode、归档用量、Docker空间、最新成功与最新verified的年龄，两者分别核对。80%预警、90%默认停止新备份尝试和非必要更新；备份还要求至少`max(1GiB, 2×已有最大归档或首份数据库估计大小)`空余及足够inode，写入中失败仍非零。仅在操作者已经评估绝对空间的特殊环境使用`backup --allow-high-usage`，它只放宽百分比，不放宽字节/inode底线，并记录在manifest；不是日常默认参数。

可信终端进一步检查：`df -h`、`df -i`、`docker system df`，仅对已确认backup/release目录执行`du -sh`。PG卷、Redis AOF、镜像缓存和备份可能在不同文件系统，要分别核对。不手工操作Docker内部日志文件。

RPO建议24小时，取决于每日备份成功可读且有恢复抽验；实际损失从选定快照开始算，失败/过期会扩大RPO，没有任意时间点恢复。RTO建议60分钟是原镜像/配置/解密材料已就绪、人工决定后的恢复执行目标，适用于当前≤1GiB规模，未实测前不作保证。事故发现、决策、制品传输、安全核对及执行恢复总耗时均需记录，不能只报告命令耗时。建议每月和重大schema变化后恢复抽验。

## 恢复到独立空目标

禁止覆盖开发库或原事故库。必须创建独立Compose项目、网络与`postgres_data`新卷，使用不同端口和独立0600运行文件；仅数据库名不同不足以证明隔离。数据库容器和卷必须是新建（当前工具限制一小时内）、归属标签正确且空白。恢复工具拒绝原实例/卷、非空schema/函数/类型及未知卷；使用单事务恢复，不运行`--clean`、`--create`、最新版迁移或downgrade。

人工真实恢复的前置条件：保留原项目维护入口；准备匹配原release的目标runtime，PG/Redis内部地址属于目标网络；准备受限的目标HTTPS入口和明确的恢复操作者。先只起目标PG，API/Worker不得运行。目标代理不得直接使用公共ACME配置做测试签发；本地完整流程使用下节的自动TLS/假服务隔离runner。真实服务器目标HTTPS、权限与切换仍需单独验证。

```bash
export RESTORE_PROJECT=tripilot-restore-20261015
export RESTORE_RUNTIME=/srv/tripilot/private/restore-runtime.env
export ORIGINAL_RELEASE=/srv/tripilot/releases/original/release.json
export BACKUP=/srv/tripilot/backups/postgresql/实际备份目录名

docker compose --project-name "$RESTORE_PROJECT" --env-file "$RESTORE_RUNTIME" \
  -f deploy/compose.production.yml up -d --wait --wait-timeout 120 db
python3 scripts/operations.py restore --project "$RESTORE_PROJECT" \
  --runtime "$RESTORE_RUNTIME" --release "$ORIGINAL_RELEASE" \
  --source-project "$TRIPILOT_PROJECT" --backup "$BACKUP" \
  > /srv/tripilot/private/restore-result.json
```

恢复预算600秒；错误非零时目标保持不可开放，不重试写入半成目标，下次重新建明确空目标。源库/卷保留用于复核，恢复文件及restore-result保持私有。随后用原release运行`src.infrastructure.cli.verify_migrations`只核对head；不得用`deploy.py deploy`启动恢复验证，因为它会运行upgrade。

在目标API/Worker从未运行、源owner无法连接目标网络且旧执行者退出已确认后，以原release的一次性migrate容器执行 `python -m src.infrastructure.jobs.reconcile --all --confirmed-stopped`；它将备份内未完成操作中断、写一次失败消息并释放permit，不重放旧任务。单owner命令不能覆盖无owner的queued任务。

然后在受控HTTPS入口启动目标原版本API/前端、新Redis；通过浏览器登录、打开原会话/消息与已存行程、核对日/项目、刷新读取和第二账号访问拒绝。核对账号安全属性、quota、operation/run关系及恢复点后标记不在目标。读取阶段不得重新生成。启动Worker后的新假任务消费另行验收，不把它算作恢复旧任务。

将实际断言和证据路径记录到私有证据文件，五项为 `relationships/application_read/authorization/zero_external_calls/source_unchanged`；只有确实完成才填写true，不能为取得收据而盲填。记录收据的命令本身不能替代这些检查：

```bash
ops verify-backup --backup "$BACKUP" \
  --restore-result /srv/tripilot/private/restore-result.json \
  --evidence /srv/tripilot/private/restore-evidence.json
```

收据绑定具体归档、manifest、原release、heads及不同目标身份。生产验证建议使用已授权的合成验收账号/行程，报告不摘录真实用户内容。本地自动runner会实际执行这些断言后再生成收据。

## Redis、JWT及代理恢复边界

| 状态 | 丢失与处理 |
|---|---|
| Redis ARQ队列/job/retry/result/执行锁 | 普通重启保留AOF；确认丢失或PG历史恢复使用新空Redis，维护、全停并确认owner退出，再all reconcile。允许遗失等待任务，明确中断，由用户新ID手动重试 |
| Redis进度快照与Pub/Sub | 活跃快照2小时、终态1小时；丢失会中断进度，PG已有结果/终态仍可读取，可能需重新进入页面，不重建历史进度 |
| Redis `tripilot:rate:*` | 60秒频率窗口重新计数；仅维护灾后初始化允许，不作常规绕过限制 |
| Redis Worker心跳 | 新实例UUID/PID-start重建，旧键不能证明当前实例或消费能力 |
| PG的操作、permit及每日quota | 不在Redis；清Redis不释放它们，不重置1000/5000或UTC日界线 |

AOF/everysec是运行持久化，会有最近写入丢失风险，不是跨PG/Redis一致性备份。不复制正在运行的Redis文件当备份，不承诺故障解除后旧任务全成功。unknown/suspect占用必须先证明旧进程退出，再收尾；不能仅等TTL。

JWT由操作者按条件手动处理，脚本不改真实密钥或账号状态：

- 本地演练自动生成独立测试密钥，不影响实际用户。
- 实际恢复时，原密钥安全且恢复点后的退出/吊销/账号停用变化可可靠核对：先补齐安全状态，保留原密钥，无需统一重新登录。
- 密钥泄露或上述变化无法核对：人工轮换JWT，更新API/Worker共同的私有配置并按维护步骤重建，旧access/refresh及同密钥签发凭据失效，用户重新登录。

轮换JWT不能补回账号停用。旧备份还可能复活已软删内容、丢失新账号/行程，并少记当天quota；必须评估保护点后的变化。没有可信同日额度依据时保持维护到下一UTC日（北京时间08:00），不因恢复退还已用调用，明确可能超出RTO。

`proxy_data`含证书/私钥/ACME账号，`proxy_config`含resume状态。正常重启保留；需要导出时先维护、停业务、优雅停代理，再导出静止卷到受限加密材料。恢复proxy_config可能带回active状态，必须先显式加载维护配置并验证503，不能由`--resume`绕过准入。无备份可按域名/DNS重签，但依赖CA网络/速率条件，不能保证即时恢复。runtime由授权操作者另存受限加密副本，丢失时从安全来源重建/轮换，不从PG恢复供应商密钥。

静止代理卷导出的示例（仅在已批准维护、加密文件系统及受限目标目录就绪时执行）：

```bash
# 前提：已确认目标project、当前制品及所有写入者归属。
dc exec -T proxy caddy reload --config /etc/caddy/Caddyfile.maintenance
dc stop -t 310 worker api frontend
dc stop -t 30 proxy
PROXY_CONTAINER=$(dc ps -aq proxy)
PROXY_IMAGE=$(docker inspect --format '{{.Image}}' "$PROXY_CONTAINER")
PROXY_DATA=$(docker inspect --format '{{range .Mounts}}{{if eq .Destination "/data"}}{{.Name}}{{end}}{{end}}' "$PROXY_CONTAINER")
PROXY_CONFIG=$(docker inspect --format '{{range .Mounts}}{{if eq .Destination "/config"}}{{.Name}}{{end}}{{end}}' "$PROXY_CONTAINER")
export PROXY_ARCHIVE=/srv/tripilot/private/proxy-snapshot-实际编号
mkdir -m 700 "$PROXY_ARCHIVE"
for PROXY_VOLUME in "$PROXY_DATA" "$PROXY_CONFIG"; do
  test "$(docker volume inspect --format '{{index .Labels "com.docker.compose.project"}}' "$PROXY_VOLUME")" = "$TRIPILOT_PROJECT" || exit 1
  docker run --rm --network none --read-only --entrypoint sh \
    -v "$PROXY_VOLUME:/source:ro" -v "$PROXY_ARCHIVE:/backup" "$PROXY_IMAGE" \
    -ec 'umask 077; tar -czf "/backup/$1.tgz" -C /source .' -- "$PROXY_VOLUME"
done
```

两份导出均要求零退出，记录归档hash与权限，不读取内容到终端。它们不包含仓库外runtime、原镜像或DNS管理权限，需单独安全保管。恢复时保留原卷，给新隔离project新建两个空卷并复核labels；以相同只读归档mount、写目标卷、无网络的临时容器执行`tar -xzf`，不得将路径指向原卷。先用原Caddy配置及匹配证书，显式覆盖启动command为`caddy run --config /etc/caddy/Caddyfile.maintenance --adapter caddyfile`，不带resume；确认HTTPS维护503后再走版本/数据/就绪核对并人工开放。原证书的CA、域名、有效期及真实TLS链仍需实机验证。本地R3仅验证合成证书和新卷恢复机制。

## 状态检查与故障定位

```bash
ops diagnose
# 可选，只允许指定技术操作ID，不接受用户正文：
ops diagnose --operation 00000000-0000-0000-0000-000000000001
```

诊断不重启容器、不写库、不提交任务。公开health只证明API存活；内部ready在3秒依赖预算中检查SQL与Redis，不包含Worker/模型/MCP，也不表示schema已核对。诊断分别显示服务状态、PG、Redis、heads、容量和可选操作/owner；PG故障时容量是unknown而非0。两后端都停时host wrapper只报告容器状态及未检查，不通过启动应用来“检查健康”。需要包含本change的后端镜像才能执行新CLI。

若需核对实际镜像、退出和重启次数，仅选择本project资源的非敏感字段：

```bash
for SERVICE in api worker; do
  CONTAINER=$(dc ps -aq "$SERVICE")
  test -n "$CONTAINER" || continue
  docker inspect --format '{{.Image}}|{{.RestartCount}}|{{.State.ExitCode}}|{{index .Config.Labels "com.docker.compose.project"}}|{{index .Config.Labels "com.docker.compose.service"}}' "$CONTAINER"
done
```

当前Worker实例心跳与消费证据分开：本实例就绪不等于可消费；消费能力必须由受控假任务queued→running/终态证明。常规检查不作付费或真实地图调用，model/mcp默认not_checked；DNS/TLS连通也不能替代协议/授权/业务可用。对外ready被代理隐藏，不输出连接串/密钥/堆栈/内部拓扑。

在可信终端复用 `docker compose ... logs --no-color --tail 200 --since 10m api worker`，按operation_id→run_id→owner及有条件可用的X-Trace-Id定位。已有OTLP禁用时不假定有trace平台；共享capacity快照取单采样/max，不相加。日志driver为local、10m×3，各服务recreate后才生效；它不限制PG/Redis/备份增长。

| 故障 | 定位与解除后的核对 |
|---|---|
| PostgreSQL不可用 | health可200、ready503；分开查SQL/Redis，容量未知。原卷恢复后读已存行程/额度，原ID复查；终态写入不明则确认owner退出再收尾，新ID单独验证 |
| Redis不可用 | ready/Worker失败，登录/模型频率保护设施不可用返回503；SSE可能断流。优先恢复原AOF卷，核对PG原任务实际状态，不默认清队列 |
| Worker停止/API运行 | health/ready仍可能200，已存数据可读但任务排队。看Worker容器、当前心跳、PG排队/deadline；队列期限后超时，迟到job不得重新执行 |
| 假LLM超时/失败 | 数据依赖可仍正常；查模型错误类型、operation/run终态与permit，已扣quota不退，人工新ID重试 |
| 假MCP故障 | 可能纯模型降级；按实际MCP失败与降级信号定位，产出行程不证明地图可达，清理连接/permit后再验证新工具调用 |

依赖unhealthy不新增autoheal。`unless-stopped`遇进程反复退出时先维护并人工stop故障服务，检查退出原因，再有界启动；不得无限循环restart/up掩盖问题。

## 更新失败与安全停止

更新前记录当前/候选release、实际image ID、配置编号、实际heads与两个release期望值、空间、旧镜像可加载、恢复操作者。进入维护、停止新写入和确认旧owner退出后生成并验证本次保护点：

```bash
ops pin --backup "$BACKUP" --reason update-20261015
ops preflight --backup "$BACKUP"
python3 scripts/deploy.py update --release /srv/tripilot/releases/candidate/release.json \
  --url https://trip.example.com --data-protection-confirmed
```

preflight必须为usable且有近期、绑定的verified+pin；人工确认标志不生成备份。原部署入口核对不可变制品、维护、旧业务停止（310秒）、本轮fresh迁移（180秒）/heads、收尾、就绪（120秒）及HTTPS；失败非零、保持维护，不当作已回滚。候选部分启动时先stop并确认退出，不只关闭浏览器。

迁移未改变、实际schema和heads精确兼容时，恢复旧制品与配置并走原入口；仅“理论向后兼容”但heads不同仍不能绕过现有严格核对。不兼容/部分生效/未知时保持维护，人工选择修复前进或在新空目标恢复备份再切换。仅换镜像不会撤销schema或恢复已改数据，不默认downgrade/自动回滚。

选择恢复备份须人工明确保护点、丢失窗口和新增/修改/删除、账号安全与quota的影响，并保留原故障卷；切换前完成原版本应用读取和安全核对。更新验收实际完成后才记录接受，至少七天且已有更新verified点再解除pin。以下ops仍绑定保护点的原release：即使现行版本已经更新，也应使用原始不可变manifest路径，不能把指向新版本的current清单传给旧保护点的accept/unpin；接受记录的reason可标明已验收的新版本：

```bash
ops accept-update --backup "$BACKUP" --reason release-accepted-20261015
# 满足七天与更新verified保护点条件后，人工执行：
ops unpin --backup "$BACKUP"
```

安全停止使用 `python3 scripts/deploy.py stop`，保留全部卷。restart只重启进程；recreate替换容器但保留命名卷。`compose down`不带卷删除参数时保留命名卷，但改project会使用新卷，可能看起来像空库。重启/重建后核对原卷ID、版本、heads、账号/行程/quota和Worker，再开放。

同一版本应用重启/重建的维护窗口示例：

```bash
# 已核对当前release、heads和保护点；不要替换为候选镜像。
dc exec -T proxy caddy reload --config /etc/caddy/Caddyfile.maintenance
dc stop -t 310 worker api frontend
# ps应无running API/Worker；如有未知任务，确认旧owner退出后按上文收尾。
dc ps -a
# 一般重启可用start；只有需要替换容器/应用日志配置时才recreate。
dc up -d --no-deps --force-recreate --wait --wait-timeout 120 api worker frontend
ops diagnose
# 先经可信终端核对原卷、实际heads及同一行程/额度；再开放。
dc exec -T proxy caddy reload --config /etc/caddy/Caddyfile
```

数据库/Redis停止与重建必须另行确认写入者退出、原卷labels和mount不变，保留原卷；`dc stop db redis`及同project的`dc up -d --no-deps --force-recreate --wait --wait-timeout 120 db redis`只重建容器。原依赖恢复后重新核对数据、API/Worker与任务状态，不把依赖容器healthy直接解释为业务已恢复。任何一步失败保持维护，不循环尝试。

删除镜像不会删除数据卷，但会损失旧制品；只能人工删除已核对无当前/回退/pin引用的具体image ID。**删除数据卷会删除数据库、队列或证书，禁止作为日常清理建议；不使用 `down -v`、`volume prune` 或 `docker system prune --volumes`。** 本地测试卷仅按本轮资源账本核对ID/labels后逐个清理。

## 本地按需演练与CI

```bash
python3 scripts/verify-operations.py --manifest /path/to/release.json --suite recovery
python3 scripts/verify-operations.py --manifest /path/to/release.json --suite faults
python3 scripts/verify-operations.py --manifest /path/to/release.json --suite update
```

使用独立source/restore项目、端口、卷、合成配置、本轮CA和默认拒绝出站。R1完整PG恢复/读取，R2新Redis与中断收尾，R3合成JWT条件分支与静止代理卷恢复（先维护503）；D1–D5覆盖上表（D5区分初始化立即失败与超时）；U1在同一干净release上注入候选Worker启动失败，实际调用部署入口，验证503/非零/数据保留，再恢复明确版本。U1不是旧生产制品跨版本升级验证。测试适配器只增加本轮overlay，并从实际Compose配置投影所选服务image，防止测试namespace guard依赖干扰版本核对；不伪造Docker退出、健康或数据库结果。

每个故障用例180秒，R1 600秒、R2/R3 180秒、U1 900秒，整轮30分钟，清理另有120秒预算；预构建下载耗时单独记录。超时/取消/违规非零，无整轮自动重试。报告在 `test-results/operations/<run-id>`，仅含脱敏证据和资源账本；私有配置、Cookie、dump、证书不上传。SIGKILL无法执行finally，凭账本核对本轮资源后人工清理。

CI只运行脚本/CLI风险回归和微型PG归档恢复，复用原job和失败汇总，不在每次push重复完整恢复、故障及浏览器演练。真实服务器存放/权限/加密、03:00定时成功与失败接收、原制品/证书恢复、实际规模RPO/RTO保持独立待验证。

同机备份只能证明流程。最低成本后续是利用已有可信电脑/NAS/服务器，通过SSH传输加密副本、异机受限目录保留最近7日及最新verified点，密钥分开保管；实际取回解密并空环境恢复后才算异机验证。也可用离线加密介质并记录实际离机频率，不默认购买或接入云服务。
