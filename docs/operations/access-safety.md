# 访问、安全与模型使用边界

本说明面向服务器操作者。应用继续使用 HttpOnly JWT Cookie；尚未提供移动端 Bearer 认证或管理后台。实际 TLS、代理链和容量需要在目标 Linux 服务器另行验收。

## 开通与管理账号

默认关闭自助注册。前端构建配置与后端运行配置应一致，前端隐藏入口不能代替后端策略。仅在可信服务器终端运行下列命令，先执行数据库迁移，再管理账号：

```bash
cd backend
uv run --locked --extra dev alembic upgrade head
uv run --locked python -m src.infrastructure.cli.accounts list
uv run --locked python -m src.infrastructure.cli.accounts create reviewer@example.com --display-name Reviewer
uv run --locked python -m src.infrastructure.cli.accounts disable reviewer@example.com
uv run --locked python -m src.infrastructure.cli.accounts enable reviewer@example.com
```

创建时交互输入密码，不在命令行参数、shell 历史或日志中记录密码。终端不能安全关闭回显时命令终止；自动化可使用 `--password-stdin` 从可信秘密存储的输出读取，勿使用包含密码字面量的 `echo`、参数或脚本。

账号列表会显示账号 id、邮箱和状态，应仅由获授权操作者查看。迁移保留既有账号的启用状态；上线前检查完整名单，逐一停用未获准账号。停用会吊销旧凭据并阻止新的模型请求；恢复后需重新登录。已经发送给供应商的请求无法撤回。

## 退出和鉴权失效

退出会吊销该账号全部既有 access/refresh 会话。当前浏览器清理状态并进入登录页；其他未关闭页面调用受保护接口收到 401 时也清理状态并进入登录页。退出不会取消此前已授权的后台任务，停用账号则拒绝任务后续模型出站。订阅在发送事件前及至多 15 秒的复核周期内检查权限。

错误登录凭据只在登录表单显示错误。403 来源或注册策略拒绝、429 频率或额度拒绝、503 设施故障不表示需要重新登录。

同一前端 origin 下的页面共享 HttpOnly Cookie。客户端以浏览器 Web Locks 串行执行 refresh、login、register 和 logout，直到响应消费完成，防止旧页面的刷新响应覆盖新登录。生产必须使用 HTTPS 及支持 Web Locks 的浏览器；本机 `localhost` 的 HTTP 测试环境也可使用该能力。不支持时拒绝这些认证写操作并提示切换地址或浏览器，不退回仅在单页面内排序。来自其他设备的会话仍由服务端 token_version 吊销管理。锁的跨页面作用域与释放规则见 [Web Locks 规范](https://w3c.github.io/web-locks/)。

## 请求额度和费用

每用户每天 1,000 次、全局每天 5,000 次实际模型请求。需求解析、工具循环、显式重试与降级的新请求分别计数；一次旅行规划可能消耗多次额度。计数在出站前消费，失败、超时、缺失用量或进程中断不退款，避免重复调用突破上限。两个额度在 PostgreSQL 中原子消费，进程或 Redis 重启不会恢复额度；计数数据库不可用时拒绝模型请求。

计数按 UTC 日界线，UTC 零点即北京时间早上 8 点。个人接口 `GET /api/v1/usage/me` 与账号菜单展示本人已用、上限、剩余和带时区的恢复时间；不公开全局或其他账号数据。调整上限后，使用同一配置重启 API 与 Worker，使所有进程采用一致限制。调整不会删除已用量；新配置生效后，下调至已用量以下会阻止后续调用。

额度按次准入，不预留一份规划的全部请求。中途耗尽会反馈失败并恢复输入；重试仍须重新准入，不会自动无限重试。

**没有应用层完整模型输入长度上限、单次输出 Token 上限或金额硬上限。** 模型调用边界不会因上下文、工具 schema 或工具返回内容的总字节数拒绝请求或静默截断；模型供应商自身的上下文窗口仍生效。请求次数和超时不能保证供应商账单固定上限。成本看板统计响应后可估算的用量，不是持久化账单；未知价格、缺失用量及 MCP、基础设施费用不能表示为免费。上线前核对所用模型价格；在供应商支持时设置项目预算或硬消费额度，并核对“预算通知”是否真的阻止继续消费。仅告警的预算不能承担硬限额。

## 密码重置现状

登录页隐藏找回密码入口，直接找回／重置页面与后端 API 仍保留。没有新增邮件服务、一次性重置令牌或 refresh rotation。当前 ConsoleEmailSender 是开发实现；诊断中链接令牌与邮箱将被遮蔽，不应将其当作生产邮件投递能力。

## 真实模型评测

真实 Eval 同样计入账号及全局额度。模型模式显式提供 `--actor`（可信账号列表中的 UUID）和
已导出的 `DATABASE_URL`；`--env-file` 选择模型与额度配置，不代替数据库环境变量。
保持 API、Worker 与 Eval 的额度配置一致。模型请求超时至多 120 秒，可以指定更短时间。
契约模式继续使用假模型，不需要数据库、账号或真实供应商。
操作命令与输出说明见 [规划 Eval](../../backend/evals/planning/README.md)。

## 验证与后续部署

运行现有 `make verify-backend`、`make verify-frontend` 和 `make verify-e2e`。浏览器验证使用真实 API、Worker、PostgreSQL、Redis 与本地协议假服务，不需要真实供应商凭据。生产部署需要另外验收 HTTPS、Cookie、实际代理来源与供应商连通性；不得将测试 HTTP / Secure=false 配置带入生产。

## 生产配置

API 与 Worker 读取同一后端配置，均设置 `APP_ENV=production`。启动拒绝不安全配置，错误只指出配置项，不输出密钥值。

| 配置 | 生产要求 / 默认 |
|---|---|
| `DATABASE_URL` / `REDIS_URL` | 生产必须显式提供有效服务端地址，不使用开发默认连接；含密码的连接串属于秘密 |
| `JWT_SECRET` | 至少 32 字节随机秘密，禁止占位值；长度不等于随机性 |
| `COOKIE_SECURE` | `true` |
| `CORS_ORIGINS` | 逗号分隔的精确 HTTPS origin，无通配、路径或认证信息 |
| `FRONTEND_URL` | 明确 HTTPS 前端地址，origin 在允许列表内 |
| `REGISTRATION_ENABLED` | `false` |
| `LLM_BASE_URL` | 明确 HTTPS 模型端点；模型与 key 由服务端配置 |
| `REQUEST_BODY_MAX_BYTES` | 65536，按实际接收字节检查 |
| `LOGIN_IP_PER_MINUTE` / `LOGIN_EMAIL_IP_PER_MINUTE` | 20 / 5，所有登录尝试计数 |
| `PAID_USER_PER_MINUTE` / `PAID_IP_PER_MINUTE` | 15 / 60，解析、轮次、创建行程与重试入口 |
| `MODEL_USER_DAILY_LIMIT` / `MODEL_GLOBAL_DAILY_LIMIT` | 1000 / 5000 |

限制值必须为正整数，不能以 0 关闭保护。前端构建配置 `NEXT_PUBLIC_API_URL` 为部署 API 地址、`NEXT_PUBLIC_REGISTRATION_ENABLED=false`；修改这些值后重新构建前端。密钥仅放在服务器秘密配置中，不进入 Git、前端 `NEXT_PUBLIC_*` 或镜像构建参数。

## 代理与来源

来源校验覆盖 `/api/v1` 的 POST、PUT、PATCH、DELETE，包括 login、refresh 和仍保留的重置 API；缺失、null、非法或不受信任 Origin 返回 403。GET、HEAD、OPTIONS 不要求此校验，CORS 预检正常。非浏览器 Cookie 客户端必须显式携带允许的 Origin，仍须通过认证与权限检查。

限流身份来自 `request.client`。运行 Uvicorn 时只信任真实反向代理 IP，例如同机代理：

```bash
uv run --locked uvicorn src.main:app --host 127.0.0.1 --port 8000 \
  --proxy-headers --forwarded-allow-ips=127.0.0.1
```

容器或其他代理拓扑改为实际可信地址范围，禁止 `--forwarded-allow-ips='*'`。限制后端端口只能由代理访问；代理清理并重建转发头，避免外部客户端伪造 `X-Forwarded-For` 改变限流身份。实际部署分别用直连伪造头、经代理真实请求验证来源身份，避免把所有用户限到同一代理 IP。

## 故障排查

| 返回 / 现象 | 检查与处理 |
|---|---|
| 启动配置错误 | API / Worker 的环境与配置项；修正配置，勿退回 development |
| 401 | 凭据失效、账号停用或全会话退出；重新登录或联系操作者 |
| 403 `untrusted_origin` | 前端真实 origin 与 CORS 配置；不要禁用校验 |
| 403 `registration_closed` | 由可信 CLI 开通账号 |
| 413 / 422 | HTTP 正文或字段超限；缩短请求或行程跨度（最多 30 天） |
| 429 | 频率限制按 Retry-After 等待；每日额度按个人恢复时间等待 |
| 503 | 检查 Redis 频率设施或 PostgreSQL 额度设施；恢复后再请求，不自动无限重试 |
| 生成中途失败 | 查看会话失败消息与 run/trace id；额度可能在生成中耗尽，供应商请求失败也计数 |

不要通过删除每日计数或把上限设 0 恢复服务。调整额度前评估真实供应商预算；已经出站的请求不能退款或撤回。

## 应用诊断保护

标准 Python logging 处理器在最终格式化时遮蔽认证 Cookie、Authorization、JWT、已注册配置中的模型／MCP 密钥、密码与 token/key 查询参数；后续安装的标准 ARQ／Uvicorn 处理器同样受保护。ConsoleEmailSender 的邮箱和重置令牌会被遮蔽。SQLAlchemy 异常只保留错误类型，SQL 文本／参数诊断被压缩，使用 request/run/trace id 与数据库健康检查定位问题。

应用 OTLP trace 导出前对属性、异常事件和状态描述进行遮蔽，保留标识、时间及模型用量信息。422 错误保留字段位置与类型，遮蔽敏感输入；正常业务响应和 Set-Cookie 不走这层日志过滤。

反向代理与云端日志需单独配置：记录不含查询参数的路径、状态码和定位 id，避免记录 Cookie、Authorization、请求正文和重置链接令牌。直接 stdout/stderr、前端日志以及绕过标准 Handler.format 的自定义日志处理器，也需在其输出边界保护；当前 Python 过滤器不能识别未标注且不在注册配置中的任意字符串秘密。不要把秘密放入 trace 资源／链接元信息或指标标签。

重新评估依赖与诊断边界时，参考本次 [锁定依赖安全审计](../../openspec/changes/archive/2026-10-13-production-access-safety/dependency-audit.md)。
