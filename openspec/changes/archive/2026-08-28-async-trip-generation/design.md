## Context

后端是 DDD 四层架构(`domain → application → infrastructure → presentation`),依赖方向从外向内。当前 `TripUseCases.create_trip`(`trip_use_cases.py:17-39`)在 HTTP 请求内调用 `planner.generate`;LLM 客户端已是 async(litellm `acompletion`)。项目内无任何队列/Redis/SSE,docker-compose 仅 postgres。`TripStatus` 已含 `generating/draft/failed`。

前端 Next.js 16 + React 19,统一走 `src/lib/api.ts` 的 `fetch` 封装(`credentials:'include'`),认证是 HttpOnly cookie,前后端跨域(localhost:3000 → localhost:8000,CORS 已开)。

## Goals / Non-Goals

**Goals:**
- 请求与生成解耦:入队 + 立即返回 generating。
- 状态实时可达:worker 完成即推,客户端无需轮询/刷新。
- 与现有 DDD 分层一致:队列与事件发布作为 domain 端口、infrastructure 实现。

**Non-Goals:**
- 不做重试/指数退避策略(arq 默认一次重试即可,超出留待后续)。
- 不做多 worker 横向扩展、监控、任务可视化。
- 不做列表页实时刷新(仅详情页;列表页依赖导航返回)。
- 不改动 `TripStatus` 枚举与数据模型(无需迁移)。

## Decisions

### 1. 队列选 arq(而非 Celery)

- 理由:项目全链路 async;arq 是 Python 原生 asyncio 队列,与 FastAPI/asyncpg/litellm 同风格,零额外进程模型负担,只依赖 Redis。
- 备选:Celery + Redis —— 工业标准但引入 prefork/线程模型、复杂配置,对练手偏重;已在 `演进方向.md` 中被列为「重量方案」。
- 取舍:arq 任务在 Redis 中保存,worker 宕机时任务结果可能丢失,但本场景是幂等的「重新生成」,可接受。

### 2. 状态推送用 Redis Pub/Sub(而非 SSE 端点轮询 DB)

- 理由:真正事件驱动、低延迟;worker 与 SSE 端点通过 channel `trip:{id}:status` 解耦;与 arq 共用同一个 Redis,不新增组件。
- 备选:SSE 生成器内每秒查库 —— 实现更简单但每连接每秒一次 DB 查询,且非实时。
- 取舍:Pub/Sub 无持久化,订阅者错过的事件不可重放;因此 SSE 端点连接时先查一次当前状态补发,已终态则直接发终态并关闭。

### 3. 前端 SSE 用 fetch + ReadableStream(而非原生 EventSource)

- 理由:原生 `EventSource` 跨域不携带 cookie,而本系统认证是 HttpOnly cookie;`fetch` 支持 `credentials:'include'`,可复用现有 `request()` 的凭证风格。
- 备选:原生 EventSource + token query param —— 需要把 JWT 暴露给前端 JS,违背现有 cookie 设计。
- 取舍:需手写 SSE 帧解析(约几十行),换取跨域 cookie 认证可用。

### 4. worker 复用 use case,状态迁移集中一处

- 新增两个 domain 端口:`JobQueue.enqueue_trip_generation(trip_id)` 与 `StatusPublisher.publish(trip_id, status)`(置于 `domain/interfaces/`,与现有仓储/服务接口同风格)。
- `TripUseCases` 拆分:`create_trip` 只建实体+保存+入队;新增 `complete_generation(trip_id)` 做「取行程 → 调 planner → 置 draft/failed → 保存 → 发布事件」。
- worker 任务 `generate_itinerary` 自建 session + 仓储 + planner + publisher,构造 `TripUseCases` 调 `complete_generation`。
- 理由:状态迁移逻辑集中在 use case,可单测、可被 worker 与(潜在)其他入口复用;worker 侧只负责装配依赖。

### 5. SSE 端点鉴权沿用现有 get_current_user + get_by_id

- 端点 `GET /trips/{id}/stream` 用 `get_current_user` 鉴权(401),再 `get_by_id(trip_id, user_id)` 校验归属(不属己则 404,与现有 `get_trip` 一致,不泄露存在性)。
- 用 starlette `StreamingResponse`(`media_type="text/event-stream"`),客户端断开靠 `request.is_disconnected()`/生成器取消感知。

## Risks / Trade-offs

- [worker 进程未启动 → 行程永远停留 generating] → 通过 `make dev-worker` 明确启动入口;前端仍显示「生成中」badge,用户可感知未完成。
- [Pub/Sub 事件丢失 → 客户端错过状态] → 连接时先查当前状态补发;终态由 SSE 关闭与详情页 `get` 兜底。
- [arq 队列任务在 Redis,重启丢失] → 可接受,生成是幂等操作,后续可加持久化/重试。
- [跨域 fetch 流式解析复杂度] → 封装在 `lib/api.ts` 单点,配单测覆盖解析逻辑。

## Migration Plan

- 无数据迁移(`status` 字段已存在)。
- 部署侧:docker-compose 增 `redis` 服务;新增 `make dev-worker`;api 与 worker 需同时运行、共用同一 Redis 与数据库。
- 回滚:切回旧同步 `create_trip` 实现即可(worker/SSE 为新增端点,不影响既有路由)。
