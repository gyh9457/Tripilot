# 单机生产部署

## 部署路线

当前方案是在一台 Ubuntu 26.04 LTS（linux/amd64）主机运行生产 Compose。Nginx 暴露 80/443，在同一 HTTPS 域名下将页面转给 Next.js，将 `/api/v1` 转给 FastAPI。API 和 Worker 共用一个后端制品，PostgreSQL（含 pgvector）与 Redis 使用内部网络和持久卷。

| 场景 | 按这个顺序执行 |
|---|---|
| 首次上线 | 确定 Git SHA → 准备服务器、DNS 和私有配置 → 在服务器构建不可变制品 → 部署空库 → 创建验收账号 → 完成真实环境验收 |
| 有数据的更新 | 备齐候选和旧制品 → 进入维护并确认旧写入者退出 → 生成 PostgreSQL 保护点并隔离恢复验证 → 固定保护点并执行 `preflight` → 部署和验收 |
| 更新失败 | 保持维护 → 核对实际 schema 和迁移 heads → 兼容时恢复旧制品与配置；否则修复前进，或在独立空目标恢复后切换 |

当前部署已上线并完成生产验证。后续首次部署或更新时，需在目标主机验证公共 HTTPS 与端口边界，并用真实模型和高德 MCP 完成一次规划，确认 SSE 到终态且刷新后读取同一结果。[历史验证记录](../../openspec/changes/archive/2026-12-01-reproducible-single-host-deployment/verification.md)

备份、隔离恢复、状态诊断、更新失败及磁盘处理见[单机运维说明](single-host-operations.md)。

本说明使用独立生产 Compose、Nginx 同源 HTTPS、Next standalone 和 API/Worker 共用后端制品。应用保持 HttpOnly Cookie JWT。真实部署不读取仓库中的开发环境文件。

## 前置条件与验证口径

目标服务器为 Ubuntu 26.04 LTS、linux/amd64，使用 Docker Engine 和 Compose 插件（至少支持 `env_file.required`、`up --wait`，建议 Compose v2.24.4+；隔离验证还要求支持 `!reset/!override`）。CI 配置使用 Ubuntu 26.04。部署、网络与业务验收在目标主机上执行。Mac 只用于开发/辅助验证；Apple Silicon 构建时显式指定 linux/amd64，不能将 linux/arm64 制品装到 amd64 主机。CentOS Stream 的 SELinux、安装和防火墙边界需要额外目标主机验证，此版本未承诺兼容。

服务器可从 2核/4GB 起做资源验证；同时运行完整观测服务或在服务器构建时可优先考虑8GB。尚未容量压测，不承诺并发数。默认生产 Compose 不启动开发观测栈；监控告警与观测保留策略后续处理。

构建机需 Git、Docker Buildx、Python3；应用服务器运行镜像，无需宿主 Python3.14/Node24（操作脚本只需系统 Python3.10+）。准备足够空间保存构建缓存、新旧镜像和数据；构建网络可访问镜像及锁文件包源。资源下载失败应修正网络条件，不能绕过锁文件。

对外启用需要域名、DNS、公共可信证书、实际供应商凭据，以及最终接入商要求的内地备案条件。云厂商和镜像仓库不作默认绑定。80/443 为应用入口，SSH 仅限运维来源；DB/Redis/API/Next/代理管理端口不发布。检查云安全组、宿主 Docker 转发/防火墙和启用的 IPv6。

A：生产制品构建、隔离 TLS 与假供应商、迁移/启动/认证/SSE/持久化等工程检查；Linux CI 与本地 macOS 辅助证据分开记录。B：真实服务器与公共证书、外部端口、真实供应商及完整规划结果刷新验收，未完成时禁止声明已达到开放门槛。

## 构建和版本传递

### CI 验证和服务器构建

推送到 `main` 后，GitHub Actions 的 **Delivery verification** 自动运行。若相对上一次成功的推送验证只改了 `docs/`、`openspec/`、根目录 `README.md` 或 `AGENTS.md`，CI 跳过隔离生产镜像构建和服务器候选构建。其余变更会执行隔离部署验证，所有检查通过后，`build-on-server` 通过 SSH 将完整 Git SHA 交给服务器构建候选。手动运行会执行完整验证，在 `main` 勾选 **Build the verified revision on the production server** 可触发服务器构建。

推送触发的运行标题包含完整 Git SHA 和提交说明。服务器构建成功后，运行摘要会列出用于手动发布的完整 SHA 和服务器候选目录。

服务器使用 `deploy` 用户的 `~/repos/Tripilot` 拉取 `origin/main`，要求 CI 提供的 SHA 与拉取到的分支头一致，然后在独立 Git worktree 中构建。该用户需要能非交互读取 Git 远端、使用 Docker Buildx 并写入 `/srv/tripilot/releases`。构建串行执行，完成后将清单和镜像引用存入 `/srv/tripilot/releases/<Git SHA>/`。Docker 已加载本机构建的镜像。失败的构建不会发布候选目录，重复运行会核对已有候选的版本和镜像身份。

使用 GitHub Actions 专用 SSH 密钥。首次安装，在服务器的可信 checkout 执行：

```bash
sudo install -o root -g root -m 0755 scripts/build-release-on-server.py /usr/local/bin/tripilot-build-release
```

在 `deploy` 的 `~/.ssh/authorized_keys` 中，将 CI 专用公钥对应的强制命令切换到新入口。沿用原来的专用公钥，保留其他公钥条目：

```text
restrict,command="/usr/local/bin/tripilot-build-release" ssh-ed25519 <CI专用公钥内容>
```

在 GitHub 仓库的 **Settings → Secrets and variables → Actions** 配置三个 Secrets：

| 名称 | 值 |
|---|---|
| `TRIPILOT_SSH_HOST` | 服务器 SSH 的域名或 IPv4 地址 |
| `TRIPILOT_SSH_PRIVATE_KEY` | 与 CI 专用公钥配对的完整私钥 |
| `TRIPILOT_SSH_KNOWN_HOSTS` | 通过可信服务器会话取得并核对的 SSH 主机公钥行，例如 `主机名 ssh-ed25519 公钥内容` |

SSH 默认端口为 22。使用其他端口时，添加 Actions Variable `TRIPILOT_SSH_PORT`，并把 known_hosts 行的主机字段写成 `[主机名]:端口`。

确认发布后，在服务器检出 `release.json` 中的 `revision`，把 `images.env` 中的 `BACKEND_IMAGE` 和 `FRONTEND_IMAGE` 填入服务器私有运行配置，再按初始化或更新流程执行部署。部署脚本核对镜像 ID、平台、Git SHA 和源码标签。保留原发布目录。Nginx、PostgreSQL 和 Redis 镜像由服务器的 Compose 按固定 digest 拉取。

### 手动在服务器构建

在干净 checkout 检出经 review 的明确版本，使用一个空输出目录：

```bash
python3 scripts/build-release.py --platform linux/amd64 \
  --output "/srv/tripilot/releases/$(git rev-parse HEAD)"
```

开发时可显式使用 `--allow-dirty` 生成实验快照。正常部署入口要求干净的发布清单。前端构建值固定为 `/api/v1` 且注册关闭，变更公开构建值后需要重新构建。运行配置、证书和服务凭据保存在服务器上。

### 发布身份与提示词追溯

构建入口将 `service_version` 写入 `release.json`，同时通过后端 Docker 构建参数 `SERVICE_VERSION` 固化到镜像。干净发布的值是完整 Git commit；API 与 Worker 使用同一不可变后端镜像，trace 与 metrics 的 OpenTelemetry resource 都使用该值作为 `service.version`。以清单中的 `revision`、`source_hash`、`service_version` 和后端 `image_id` 关联代码与制品；运行配置不要覆盖 `SERVICE_VERSION`。进程读取构建值，不在模型调用时执行 Git。直接源码运行或未注入身份的开发镜像使用 `unknown`。

`--allow-dirty` 的开发制品使用 `<Git-SHA>-snapshot-<源码摘要前12位>`，完整摘要和 `dirty=true` 留在清单。该值表示工作树快照，不能声称其内容精确等于该 Git commit；源码摘要也不是完整请求重放承诺。正常生产部署仍拒绝 dirty 清单。

后端镜像保留 `.py` 源码，用于启动时生成并缓存固定提示词清单。模型调用 span 的 `tripilot.prompt.id`、`tripilot.prompt.digest`、`tripilot.prompt.stage`、`tripilot.prompt.manifest_format` 和 `tripilot.tools.schema_digest` 分别关联用途、固定组合、调用阶段及实际工具定义；动态需求、行程和工具结果不进入身份字段。源码不可读时标记 `unavailable` 并省略不可靠摘要；兼容调用缺少身份时为 `untracked`。指纹不新增为指标标签。

这些信息仅保证已采样并保留的 trace 可追溯；未保留调用不能承诺事后查询，也无需为追溯保存完整请求。发布后检查 API 与 Worker 已保留 span 的 resource 版本与清单一致，并核对三个生产用途的身份属性；本地受控测试不能代替生产采样验收。回滚仍按下方 schema 兼容性条件恢复旧代码镜像，提示词组合随镜像回滚；已有评测报告保留原身份，不回写历史证据。

## 私有运行配置

当前 Tripilot 生产服务器已有运行配置。执行部署、账号管理或排障命令前，设置：

```bash
export TRIPILOT_RUNTIME_FILE=/home/deploy/.config/tripilot/runtime.env
```

以下为新服务器初始化时的路径示例：

```bash
# 以下目录在 checkout 之外，路径按宿主权限调整。
install -d -m 700 /srv/tripilot/private
install -m 600 deploy/.env.production.example /srv/tripilot/private/runtime.env
export TRIPILOT_RUNTIME_FILE=/srv/tripilot/private/runtime.env
```

用可信编辑器填写运行文件。不得输出文件内容到日志、聊天或报告。将 release `images.env` 中两个非敏感 image ID 填入 `BACKEND_IMAGE/FRONTEND_IMAGE`，设置实际 SITE_ADDRESS、POSTGRES 密码、DATABASE_URL、JWT_SECRET、精确 HTTPS 来源/前端地址、HTTPS 模型端点/模型/key、高德 MCP key。数据库 URL 密码中的特殊字符按 URL 编码；运行文件是 Compose env 文件，不用 shell source 执行，字面 `$` 等按 Compose env 格式处理。

必须保持 APP_ENV=production、Secure=true、注册=false、1000/5000。不增加模型整体输入、单次输出 token 或金额硬上限。API/Worker 的生产校验拒绝关键数据库/Redis 配置缺失或不安全认证/来源；CORS_ORIGINS 与 FRONTEND_URL 对应实际前端 HTTPS 地址。

运行文件权限0600、秘密不进 Git/镜像/构建参数/NEXT_PUBLIC。环境注入不是加密存储；Docker/宿主授权操作者可能读取环境，因此严格限制相关权限。不使用 `set -x`、展开的 compose config、config --environment、env 或完整 inspect 输出验证秘密。

```bash
python3 scripts/deploy.py config
```

预期 `config: complete`，quiet 校验无展开内容。每个服务必须使用固定 digest 或本地 image ID，不接受可漂移标签。默认专用代理子网若与现有宿主网络冲突，同时调整 PROXY_SUBNET/PROXY_IP；不将 Uvicorn 信任改成 `*`。

## 演示站观测界面

启用 `OBSERVABILITY_PUBLIC_ENABLED=true` 后，Tripilot 登录会话可以访问同域的
`/grafana/` 和 `/jaeger/`。所有有效的演示账号均可查看共享指标和链路。
Nginx 校验页面和查询请求，Grafana 为这些账号分配 Viewer 角色。

启用前在单独的观测 Compose 中设置以下配置。

- 将 Grafana 接入 `tripilot-production_edge`，网络别名设为 `grafana-monitoring`。
  Grafana 的 `GF_SERVER_ROOT_URL` 设为生产 HTTPS URL 加 `/grafana/`，并设置
  `GF_SERVER_SERVE_FROM_SUB_PATH=true`、`GF_AUTH_PROXY_ENABLED=true`、
  `GF_AUTH_PROXY_AUTO_SIGN_UP=true`、`GF_AUTH_PROXY_WHITELIST=<PROXY_IP>` 和
  `GF_USERS_AUTO_ASSIGN_ORG_ROLE=Viewer`。保持匿名访问关闭。
- Jaeger 的查询服务通过现有私网别名 `tripilot-otlp-traces:16686` 访问。
  保持 Jaeger 的内部 base path 为 `/`，Nginx 会去掉外部路径前缀。
- Prometheus、OTLP 采集入口和 Grafana、Jaeger 的原生端口继续通过私网访问。
  从外网检查直接访问和无会话访问均被拒绝，随后验证普通账号登录、
  Grafana 图表、Jaeger 链路详情、退出和主站健康。回退时将开关恢复为
  `false` 并重新加载运行配置。

## 并发边界与参数调整

API 与 Worker 从同一私有运行文件读取参数。PostgreSQL 统一保存接纳与运行状态；
多个 API 进程和 Worker 共享 A/U/W/L/M。以下仅为待实机验证的保守初值：

| 参数 | 初值 | 约束的工作 |
|---|---:|---|
| `API_HTTP_CONCURRENCY_LIMIT` (H) | 32 | 每 API 的 Uvicorn 连接/任务保护，SSE 和普通请求都计入；过载返回普通503 |
| `PLANNING_ACTIVE_LIMIT` (A) | 4 | 全局 reserved、dispatch_pending、queued、running、suspect 操作总数 |
| `PLANNING_USER_LIMIT` (U) | 1 | 每用户活动操作数，须小于 A，防止单用户占满全局 |
| `PLANNING_EXECUTION_LIMIT` (W) | 1 | 全局声明执行的规划运行，且作为每 Worker 的 ARQ max_jobs；须≤A |
| `PLANNING_MODEL_LIMIT` (L) | 2 | 实际模型出站请求，API 解析和 Worker 共用 |
| `PLANNING_MCP_LIMIT` (M) | 1 | 从建立到关闭的 MCP 会话，覆盖任务内部并行工具调用 |

等待生成的数量 Q 是 dispatch_pending/queued 的子集；它与正在解析/执行的工作一起受 A 约束。
因此 A 不是另一个可叠加的队列名额。每日1000/5000按实际模型请求计数，与 L 独立。
当前生产 Compose 为一个 API、一个 Worker；增加进程前保持全部实例参数一致，并重新验证
连接预算和 HTTP/SSE 余量。参数下调不取消已有运行；停止接纳新工作，待其结束后符合新边界。
配置 U≥A 或 W>A 会拒绝启动。

`PLANNING_MAP_CONTEXT_MODE` 默认是 `original`，Worker 保留原有的模型工具结果文本。
设为 `compact` 并重建 Worker 容器后，已识别的高德地点结果移除照片列表，
已识别的步行、驾车和骑行结果移除轨迹点串，保留地点字段、路线耗时和距离。
无有效精简结果时沿用原始模型文本。封面与局部修改校验使用本地工具证据。
完整工具文本保留至多 65,536 个字符。精简结果可超过旧的 4,000 字符截断线，以保留完整 JSON。
对照使用相同模型和请求，`gen_ai.chat` 的 `tripilot.map_context.mode` 记录使用的模式。

期限初值为解析150秒、排队600秒、生成300秒、模型120秒；外部permit和入队分别最多等5秒。
每5秒扫描未派发/排队期限，执行owner超过期限及15秒清理宽限后标记suspect。
普通成功/失败/超时事务收尾后释放活动容量；suspect保留活动与外部名额，直到确认进程退出。
调整生成期限时同步调整 Compose 的310秒停止宽限和部署脚本停止等待，避免将新配置截断。

PG每进程池5且无overflow，取连接/命令等待5秒。API Redis业务池8、订阅池8（共16），
Worker业务池8，各进程ARQ池最多8；订阅使用独立池，不应用普通命令的5秒读超时。
HTTP模型客户端由进程生命周期持有并关闭。数据库预算按实际进程数求和并给迁移、运维、
监控留余量；Redis连接也包含 ARQ、本地检查及订阅。H不能作为业务容量承诺。

调整顺序：先固定 A/U/W/L/M 和进程数，通过 `make verify-concurrency`；再以
`make explore-capacity CAPACITY_LEVELS=3,6 CAPACITY_REPEAT=2` 观察等待、拒绝、延迟及资源余量。
在真实服务器重复测定后逐项调参，保留每轮制品、配置、负载和报告。真实供应商的耗时、
速率限制和故障行为需要另行有限验证；假服务吞吐不能用来承诺生产并发。

用户并发超限返回429 `user_concurrency_exceeded`，全局容量不足返回503
`system_capacity_exceeded`，外部名额等待失败返回503 `external_capacity_unavailable`。
用户并发拒绝不承诺恢复时间；全局/外部容量拒绝提供5秒 Retry-After 作为最早手动重试建议，不能保证5秒后有名额。频率限制和每日额度的 Retry-After 沿既有语义。
同ID仍处理中返回409，载荷冲突返回409；未知网络结果保留原ID查询/重放，明确失败后由用户
发起新ID。关闭页面仅释放SSE订阅，不取消后台任务，前端重连有次数与时间边界。

共享容量快照由现有 `tripilot.capacity.current` 输出 active/queued/running/model/mcp；
多个进程的全局快照应取max或查看单一采样，不能相加。接纳/拒绝及终态计数和排队/执行耗时
沿现有指标输出，日志仅保留操作/运行关联与结果，不记录模型输入或用户行程内容。

### 确认旧owner退出后的回收

不能只因心跳或TTL过期就释放正在执行的名额。先保持维护、阻止新请求，依据关联日志确认
确切owner及其API/Worker进程已经退出；必要时停止/终止该进程，并确认其所有子进程退出。
再用同版本后端运行一次维护命令：

```bash
# 使用现有生产运行环境；owner来自该进程关联记录。
python -m src.infrastructure.jobs.reconcile --owner '<已确认退出的owner>' --confirmed-stopped
```

命令只将该owner残留操作收尾为interrupted并释放其permit，不重新执行任务。
`--all --confirmed-stopped` 仅适用于已确认使用该数据库的全部API/Worker都退出；也将历史无运行
记录的PLANNING安全收尾。部署脚本在维护窗口自动执行此路径，前提是该Compose项目拥有全部
生产API/Worker。若还有项目外实例，须全部停止并核对后才能部署；不得以一个容器已停止
代替所有owner退出。维护失败保持关闭入口，不删除数据、不重置每日额度。

## 接入宿主机 Nginx

如果宿主机 Nginx 已监听 80/443，保留已有站点，为 Tripilot 增加独立域名。使用 Docker Engine 28 或更新版本，并在外网确认无法直接访问 8443。下面的值填入服务器私有运行文件：

```dotenv
SITE_ADDRESS=tripilot.example.com
FRONTEND_URL=https://tripilot.example.com
CORS_ORIGINS=https://tripilot.example.com
HTTPS_PORT=443
PROXY_HTTP_BIND=127.0.0.1:0
PROXY_HTTPS_BIND=127.0.0.1:8443
```

`HTTPS_PORT` 是公开地址的端口。`PROXY_HTTPS_BIND` 单独指定容器 HTTPS 的宿主机映射。容器 HTTP 映射使用自动分配的本地端口，宿主机继续处理公网 HTTP 跳转和证书挑战。容器仍从 `PROXY_CERT_DIR/live/<域名>/` 加载 `fullchain.pem` 和 `privkey.pem`。

在宿主机 Nginx 增加以下 HTTPS 站点。域名和证书路径按实际值替换。如果域名发布了 AAAA 记录，按已有站点方式补上 IPv6 监听。

```nginx
server {
    listen 443 ssl;
    server_name tripilot.example.com;
    ssl_certificate /etc/letsencrypt/live/tripilot.example.com/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/tripilot.example.com/privkey.pem;

    location / {
        proxy_pass https://127.0.0.1:8443;
        proxy_ssl_server_name on;
        proxy_ssl_name tripilot.example.com;
        proxy_ssl_verify on;
        proxy_ssl_verify_depth 3;
        proxy_ssl_trusted_certificate /etc/ssl/certs/ca-certificates.crt;

        proxy_http_version 1.1;
        proxy_set_header Connection "";
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $remote_addr;
        proxy_buffering off;
        proxy_read_timeout 370s;
    }
}
```

启动容器 Nginx 后，从宿主机用 `openssl s_client -connect 127.0.0.1:8443 -servername tripilot.example.com` 保持一个 TLS 连接。在容器网络命名空间运行 `ss -tn state established '( sport = :443 )'`，把该连接实际显示的对端 IPv4 填入 `PROXY_TRUSTED_PEER`。可以用宿主机的 `sudo nsenter -t <proxy容器PID> -n ss ...` 查看。部署脚本会重建代理并读取此值。内层仅信任这个地址提供的 `X-Forwarded-For`，外层用实际连接地址覆盖客户端自带的头。

宿主机 `nginx -t` 通过后重载。先从宿主机和外网验证证书和 HTTPS 入口，再按初始化流程部署。部署后检查不同客户端的限流身份、伪造转发头以及 SSE。证书续期后分别重载宿主机 Nginx 和容器 Nginx。

## 证书签发与续期

DNS A/AAAA 指向实际主机，只发布已可用的 IPv6。宿主机安装 Certbot，开放 80/443。生产 Compose 默认只读挂载 `/etc/letsencrypt` 与 `/var/lib/tripilot/acme`。先建好这两个目录。若用 `PROXY_CERT_DIR` 或 `PROXY_ACME_WEBROOT` 修改位置，Certbot 也必须使用同一组目录。挂载完整 Certbot 树，保留 `live/` 指向 `archive/` 的相对链接和私钥权限。

以下示例使用默认目录和 Compose 项目。将 `trip.example.com` 与邮箱替换为实际值，证书名须与运行文件中的 `SITE_ADDRESS` 一致，填写域名即可。第一次启动代理时，证书就绪前仅提供 HTTP 挑战，其余请求返回 503。

```bash
sudo install -d -m 0700 /etc/letsencrypt
sudo install -d -m 0755 /var/lib/tripilot/acme
docker compose --project-name tripilot-production --env-file "$TRIPILOT_RUNTIME_FILE" \
  -f deploy/compose.production.yml up -d --wait proxy
sudo certbot certonly --webroot --webroot-path /var/lib/tripilot/acme \
  --cert-name trip.example.com --domain trip.example.com \
  --email operator@example.com --agree-tos --non-interactive
python3 scripts/deploy.py reload-proxy
```

如从旧 Caddy 切换，提前安排维护窗口并保留原制品、运行配置和旧证书卷。让旧代理进入维护，再用同一 Compose 项目替换 `proxy` 服务，避免两个代理争用 80/443。切换期间沿用既有数据库和 Redis 卷，并按更新流程保护数据。

为该证书配置 Certbot 定时续期。在宿主机 `/etc/letsencrypt/renewal-hooks/deploy/` 安装仅由 root 可写的可执行脚本。以下是站点专用示例。将路径和 `tripilot-deploy` 替换为实际部署配置及其运维账号：

```sh
#!/bin/sh
set -eu
[ "${RENEWED_LINEAGE:-}" = /etc/letsencrypt/live/trip.example.com ] || exit 0
exec /usr/sbin/runuser -u tripilot-deploy -- /usr/bin/env \
  TRIPILOT_RUNTIME_FILE=/srv/tripilot/private/runtime.env \
  TRIPILOT_PROJECT=tripilot-production \
  /usr/bin/python3 /srv/tripilot/current/scripts/deploy.py reload-proxy
```

`reload-proxy` 使用与部署相同的项目锁，先运行 `nginx -t`，再请求 Nginx 重载。若续期钩子与发布冲突，发布结束后补执行该命令。检查定时任务日志和外部实际证书有效期，并执行 `certbot renew --dry-run` 验证挑战。HTTPS 启用后，80 端口仍提供 ACME 路径，其余请求跳转到同一 HTTPS 地址。

## 初始化与账号

先完成证书签发。以下 URL 为实际公开 origin，必须与运行配置 FRONTEND_URL 一致，不带末尾斜杠或路径。

```bash
python3 scripts/deploy.py deploy \
  --release /srv/tripilot/releases/<版本>/release.json \
  --url https://trip.example.com --data-protection-confirmed
python3 scripts/deploy.py account --account-args create reviewer@example.com --display-name Reviewer
python3 scripts/deploy.py status
```

首次初始化的确认标志表示操作者已确认目标为空的新数据环境；若目标已有数据，必须先确认可用数据保护点。deploy 与 update 均要求该标志，不能通过 deploy 绕过已有数据的更新检查。

部署入口先核对不可变制品和公开 origin，再启用维护响应、停止旧业务、启动 DB/Redis 并等待健康。本轮新建 `run --rm` 迁移进程，将空库升级并核对 packaged heads，确认旧 API/Worker 容器已退出后收尾其残留运行；任一步失败返回非零，保持维护，不让旧迁移 Exited(0) 放行。内部 API readiness 检查 SQL/Redis；Worker 使用当前实例 UUID/PID-start、短周期心跳及依赖检查，旧实例健康键不能代替新实例。

完成内部就绪后验证 HTTPS 维护入口，再激活路由并检查页面和 API。任何检查失败不报告部署成功；激活后检查失败恢复维护。`/api/v1/health` 只证明接口存活；内部 `/api/v1/health/ready` 不对外开放。healthcheck 不等于业务主路径或自动故障恢复。

代理首次启动默认维护。部署入口等待代理健康，清除 `proxy_state` 卷中的开放标记，并确认当前启用了 TLS 维护入口，再停止旧应用。成功激活后标记持久保存，普通重启恢复上次入口状态。签发和续期配置保存在宿主机 Certbot 目录。

账号 create 交互输入密码，不在 argv/历史中传密码；自动化只能通过已有 `--password-stdin` 接安全秘密源。可信 CLI 的 list/disable/enable 方式见 [访问与安全](access-safety.md)。部署完成不代表账号验收完成：实际浏览器登录、受保护访问、注册关闭及主路径需要按下方验收。

## 更新与停止

先保留旧 release 和运行配置，再按[更新运维流程](single-host-operations.md#更新失败与安全停止)确认恢复责任人。更新前须取得隔离恢复验证通过且已固定的 PostgreSQL 保护点，确认 `preflight` 返回 `usable`，再为候选版本设置新 image ID 并执行更新。`--data-protection-confirmed` 仅记录操作者的确认。

```bash
python3 scripts/deploy.py update \
  --release /srv/tripilot/releases/<新版本>/release.json \
  --url https://trip.example.com --data-protection-confirmed
python3 scripts/deploy.py stop
```

更新先进入维护、阻止新请求，再给 Worker 最多300秒完成在途任务，容器停止宽限310秒，随后停止旧应用、执行本轮迁移、核对并起新应用。可能出现维护窗口，不保证零停机。超时/强制终止任务由操作者核对已有状态，部署入口在确认所有旧 API/Worker 已停止后，以维护命令将残留运行收尾为 interrupted，再启动新应用。用户可以明确发起一次新操作；系统不自动重新生成。

停止仅停止容器，保留 PostgreSQL、Redis AOF、代理状态卷和宿主机证书；重新启动仍走 deploy 的本轮迁移与检查。**不要用 down -v、volume prune 或删除数据目录作为生产停止/修复步骤。** Redis everysec AOF 不是备份，崩溃可能丢失最近写入。

## 故障处理

| 现象 | 操作与停止条件 |
|---|---|
| 配置/版本核对失败 | 修正配置项或重新加载匹配制品，不改成 development/test |
| 迁移失败/heads 不一致 | 保持维护，核对数据库状态与目标版本；迁移可能部分生效，不直接 downgrade |
| 迁移容器尚在运行或清理无法确认 | 部署入口拒绝下一轮部署/更新/停止；操作者核对本 project 的 migrate 容器并有界停止，确认数据库状态后重试，不批量删除容器 |
| DB/Redis/Worker 未就绪 | 查看内部健康和脱敏诊断，修复依赖；healthcheck 本身不负责自动恢复 |
| 证书/HTTPS 检查失败 | 检查解析、80/443、CA 出站、时间、Certbot 挂载及重载结果，不关闭证书校验 |
| 新应用失败 | 只有确认 schema 与旧代码兼容才能恢复旧制品，否则修复前进或按独立数据恢复方案处理 |
| SSE 延迟/断开积累 | 检查 Nginx API 路由的响应缓冲和读取超时，再检查上游资源。订阅断开后后台任务继续执行 |

操作脚本不输出展开环境、连接串或供应商 key。查看服务日志应在可信终端并确认脱敏；报告只保留版本、状态、资源标识及必要定位信息，不包含 Cookie、账号密码、真实令牌、prompt 或数据库快照。脚本打印非零失败不代表已经回滚。

## 验收

在无私有 .env 的干净工作区执行：

```bash
python3 scripts/build-release.py --platform linux/amd64 --output /tmp/tripilot-verification-release
./scripts/verify-deployment.sh --manifest /tmp/tripilot-verification-release/release.json
# macOS 辅助检查可明确使用 linux/arm64；未提交的本地改动仅在构建时加 --allow-dirty。
```

预期验证退出码0，`test-results/deployment/<run-id>/summary.json` 为 passed，严格协议与防火墙审计无意外出站；每轮仅清理自己的临时容器/卷，不连接现有数据。CA 和私有合成配置只在本轮临时目录/容器生效，不安装进宿主信任库。失败时同目录保留已经生成的脱敏诊断；不可捕获终止后根据 run-id 核对并清理自己的资源。

隔离生产镜像验证运行资源、实际结果与覆盖边界见 [实施验证记录](../../openspec/changes/archive/2026-12-01-reproducible-single-host-deployment/verification.md)；不得用原 `make verify-e2e` 的 APP_ENV=test/HTTP/Secure=false 通过结果代替生产 HTTPS 验证。既有测试继续作为回归。

开放真实用户访问前逐项记录 B：

1. 实际 Ubuntu 26.04 LTS 版本和 linux/amd64 架构、Docker/Compose、Git SHA/image ID、DB heads 和重启后数据。
2. 外部浏览器公共可信证书、HTTPS 跳转及安全 Cookie；IPv4/已启用 IPv6 实际端口与代理身份，伪造头不能改变限流身份。
3. 可信 CLI 开通账号后真实登录；真实模型/MCP DNS/TLS/协议可用，并有地图工具参与，不将降级算通过。
4. 一次实际完整规划，SSE 进度到终态；刷新/侧栏重新进入读取同一结果，不重复生成。真实验证计入1000/5000额度。

目标主机上的备份调度、异机恢复、容量与恢复耗时按实际环境验证。监控告警、多机/高可用、自动 CD 与原生客户端认证单独迭代。
