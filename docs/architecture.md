# 系统架构与交互协议

本文档说明 Tripilot 的后端分层、前端路由、认证机制、会话上下文感知规划以及安全交付边界。核心领域概念定义见 [GLOSSARY.md](../GLOSSARY.md)。

## 后端分层（DDD）

```text
presentation  →  application  →  domain  ←  infrastructure
   (routes)      (use_cases)   (entities)     (persistence/llm/auth/jobs)
```

依赖方向：外层依赖内层，`domain` 层不依赖任何外部框架或基础设施库。

- **domain** — 核心业务对象（`Trip`、`User`、`Day`、`TripItem`、`Conversation` 等）、值对象、领域服务与 Repository 接口
- **application** — 用例编排（`AuthUseCases`、`TripUseCases` 等）；会话规划轮次按当前用户加载持久化消息与关联 Trip，构造受限上下文并统一记录、解析和生成
- **infrastructure** — 技术实现：SQLModel / PostgreSQL（含 pgvector）持久化、JWT 认证、LiteLLM 客户端、LangGraph 规划编排、高德地图 MCP 客户端、ARQ + Redis 异步任务与进度推送、OpenTelemetry 观测
- **presentation** — FastAPI 路由、Pydantic schemas、依赖注入与中间件

## 前端路由

| 路由 | 权限 | 说明 |
|------|------|------|
| `/login` | 公开 | 登录表单 |
| `/register` | 公开 | 默认说明注册未开放，启用注册时显示表单 |
| `/forgot-password`、`/reset-password` | 公开 | 保留直接访问，登录页不展示找回入口 |
| `/` | 需登录 | 新建规划会话 |
| `/conversations/[id]` | 需登录 | 规划对话及已保存行程；`?readonly=1` 为只读行程视图 |
| `/internal/knowledge-evals` | 需登录（管理员白名单） | 内部 RAG 评测报告查看控制台，由 `KNOWLEDGE_EVAL_ADMIN_USER_IDS` 控制访问 |

## 认证流程

- 后端使用 **httpOnly Cookie** 传递 JWT，登录/注册后通过 `Set-Cookie` 下发
- 前端 Client Components 通过 `credentials: 'include'` 自动携带 Cookie
- 前端通过 `AuthContext`（`AuthProvider` + `useAuth`）管理认证状态

默认通过可信命令行开通账号，退出登录会吊销全部既有会话。所有 API 写请求必须携带精确允许的 `Origin`，非浏览器 Cookie 客户端也需显式提供；受保护接口返回 401 后前端清理状态并跳转登录页。

个人用量接口和账号菜单只展示本人实际模型请求次数；一次规划可能触发多次模型请求，没有应用层输出 Token 或金额硬上限。生产配置、账号管理、使用限制与故障排查详见 [访问、安全与模型使用边界](operations/access-safety.md)。

## 会话上下文感知的行程规划

- 规划对话使用 `POST /api/v1/conversations/{conversation_id}/turns`，请求体为 `{"message_id":"<UUID>","text":"下个月去东京"}`。
- 同一次请求的网络重试应复用 `message_id`；同 ID 不同文本返回 `409`。
- 响应包含服务端解析的 `parsed`、已保存的 `user_message` / `assistant_message`，以及生成时的 `trip`（否则为 `null`）。
- 客户端不提交历史、结构化需求或 Trip 摘要；会话与 Trip 均按当前登录用户校验。已完成轮次会重放原结果，避免重复解析或扣额度。
- 旧 `POST /trips/parse` 仅用于无状态单轮解析，不接受 `history`；会话 UI 不再调用它，也不再分别追加消息和创建 Trip。
- 旧 parse、直接 `POST /trips` 和 `generation/retry` 均需 `Idempotency-Key: <UUID>`；网络结果未知时保留原标识，通过 `GET /api/v1/operations/{operation_id}` 查询本人操作。明确失败后用户手动重试使用新标识，已有活动运行时不同标识不会覆盖它。

刷新或重新进入会话后，服务端会从该会话已保存的规划消息恢复需求；已有 Trip 时，用目的地、日期、偏好及按天排列的项目名称/时间作为修改基线。生成失败后调用 `POST /api/v1/conversations/{conversation_id}/generation/retry`（无需请求体），后端从该会话和 Trip 重新构造输入。

规划历史最多保留最近 12 条、共 8,000 字符，单条最多 2,000 字符；更早的细节可能被裁剪。当前版本没有跨会话长期记忆，也不提供跨数据库与 Redis 的严格分布式 exactly-once 保证。

已发布行程支持单日/时段局部修改、失败保留原方案和修改前后比较，详见 [局部修改使用及迁移说明](partial-itinerary-revisions.md)。

## 安全与交付边界

- Cookie 认证保留 `HttpOnly` / `SameSite=Lax`，并通过写请求的精确 `Origin` 校验提供来源防护。生产启动要求 `COOKIE_SECURE=true`、明确 HTTPS 来源及随机密钥；测试 HTTP 配置不得用于生产。
- 登录页隐藏找回密码入口，直接重置页面及后端仍保留。当前 `ConsoleEmailSender` 不具备生产邮件投递能力，尚未实现一次性重置令牌和 refresh token rotation。
- 当前会话页面通过客户端请求携带 Cookie。TLS、可信代理链与真实供应商连通性需在目标部署环境单独验收。
- 依赖安全处置历史记录见 [安全审计归档](../openspec/changes/archive/2026-10-13-production-access-safety/dependency-audit.md)。
