# 设计说明：第一阶段端到端可观测性

## 1. Context

当前生成路径为：FastAPI `POST /trips` → `TripUseCases.create_trip` → PostgreSQL → `ArqJobQueue.enqueue_trip_generation` → Worker `generate_itinerary` → `TripUseCases.complete_generation` → LangGraph → LiteLLM/MCP → PostgreSQL → Redis publish → SSE stream。

现状只有 MCP 与封面图降级的局部文本日志；ARQ 参数只包含 `trip_id` 与 `user_id`，HTTP 和 Worker 没有 trace context；LiteLLM usage 未被保留；数据库、Redis 与 SSE 没有可关联的阶段记录。现有生成重试、MCP 限流退避、连续失败熔断和纯模型降级均已具备，本变更只观测这些行为，不改变策略。

## 2. Goals

- 使用 `trace_id` 查看一次行程创建到异步状态发布的完整调用树。
- 使用 `trip_id` 检索该行程的生成 trace 与 SSE 状态交付 trace。
- 记录关键耗时、模型与 Token、可用成本、调用次数、重试、熔断、降级与标准错误类型。
- 默认不记录凭据、Prompt、用户内容、工具参数与工具结果。
- 使用 OpenTelemetry API/SDK 与 OTLP，避免业务代码绑定 Jaeger 或其他供应商。
- 观测系统故障时 fail-open，不影响业务。

## 3. Non-goals

- 生产级 Jaeger/OpenSearch 部署、容量规划、保留周期、备份与权限体系。
- 指标告警、SLO、Grafana/Loki/Prometheus 平台建设。
- 前端浏览器 tracing。
- Prompt、completion 或 MCP 内容采集，即使 OTel GenAI 规范允许显式启用也不开放。
- 将 `trace_id` 存入业务数据库。
- 修改 `ConsoleEmailSender` 或清理本变更未触达的既有日志。
- 修改现有重试次数、熔断阈值或降级行为。

## 4. Decisions

### D1. 统一初始化，OTLP/HTTP 导出

新增基础设施模块集中创建 `TracerProvider`、`BatchSpanProcessor` 与 OTLP/HTTP exporter，并配置资源属性：API 使用 `service.name=tripilot-api`，Worker 使用 `service.name=tripilot-worker`。配置项仅包括启用状态、OTLP endpoint、服务环境和采样率；默认关闭，避免未配置环境尝试联网。

FastAPI 与 SQLAlchemy 使用官方 instrumentation。HTTP instrumentation 不捕获请求/响应 body，不配置 header capture；SQLAlchemy 不记录 SQL 参数。Redis/ARQ 不依赖自动 instrumentation，关键操作由手工 span 保证语义和敏感边界可控。

采用 W3C Trace Context 默认 propagator。第一阶段不传播 baggage，避免用户属性跨进程扩散。

### D2. HTTP 响应暴露 trace_id

FastAPI middleware 在请求处理后读取当前有效 span context，将 32 位小写十六进制 trace ID 写入 `X-Trace-Id`。没有有效 span 时不写该 header。错误响应同样经过 middleware，因此只要 server span 有效即可返回 ID。

创建或读取到行程后，业务边界调用小型 helper 给当前 span 设置 `trip.id`。不记录 `user_id`、conversation 内容或偏好。

### D3. ARQ 传播使用显式 carrier 参数

`JobQueue.enqueue_trip_generation` 的接口不引入 OpenTelemetry 类型，基础设施实现负责把当前上下文注入 `dict[str, str]`，作为第三个任务参数传给 ARQ。payload 只允许 `traceparent` 与可选 `tracestate`。

Worker 任务入口增加 `trace_carrier: dict[str, str] | None = None`，兼容没有 carrier 的历史或测试调用。Worker 从 carrier 提取 context，创建 `process generate_itinerary` CONSUMER span，并在作用域内执行整个 `complete_generation`。无效 carrier 由 propagator 当作空 context 处理，不抛业务错误。

入队操作创建 `enqueue generate_itinerary` PRODUCER span，采用 OTel messaging 属性。单消息/单消费者场景以生产者上下文作为 Worker span parent，得到一条连续 trace。

### D4. Redis 发布与 SSE 使用 carrier + span link

`RedisStatusPublisher.publish` 在消息 JSON 的新增 `trace` 对象中注入 W3C carrier。`trip_id/status/failed` 保持原字段与含义，前端无需改动。

SSE 请求本身由 FastAPI server span 表示，它与浏览器连接上下文相关。收到 Redis message 后，从 `trace` 提取状态产生上下文，为一次状态交付创建短 span：以当前 SSE span 为 parent，并向状态产生 context 添加 link。这样既不改变长连接的 parent，又能从生成 trace 跳转到交付记录。初始数据库状态快照没有 Redis 产生上下文，只作为 SSE 请求内的普通事件记录。

### D5. 关键业务 span 边界

只在跨进程、外部调用或对排障有直接价值的阶段创建 span：

- `trip.create` / `trip.generation`
- `enqueue generate_itinerary` / `process generate_itinerary`
- `langgraph.invoke`、`langgraph.generate`、`langgraph.validate`
- 每次 `gen_ai.chat`
- `mcp.list_tools`、每次 `mcp.call_tool`
- `trip.persist`（业务级保存；底层 SQL 由 SQLAlchemy instrumentation 展开）
- `publish trip.status`、`deliver trip.status`

不为普通实体转换、纯 helper 或每条日志创建 span。

### D6. GenAI usage 与生成汇总

LiteLLM wrapper 在收到 `ModelResponse` 后，从响应读取实际模型、usage 和 finish reason。调用 span 使用当期 OpenTelemetry GenAI 语义属性：`gen_ai.request.model`、`gen_ai.response.model`、`gen_ai.usage.input_tokens`、`gen_ai.usage.output_tokens`、`gen_ai.response.finish_reasons`。

成本通过 LiteLLM 已有的 cost calculator 基于实际响应计算；计算失败或模型价格未知时省略。不得为了成本观测再次调用外部服务。

一个局部、基于 contextvars 的 `GenerationTelemetry` 只在 `trip.generation` 作用域累计 LLM/MCP 调用次数、Token 和成本。每次调用结束更新累计器，生成根 span 结束前写入：

- `tripilot.llm.call_count`
- `tripilot.mcp.call_count`
- `tripilot.gen_ai.input_tokens`
- `tripilot.gen_ai.output_tokens`
- `tripilot.gen_ai.cost.usd`（仅有可靠值时）
- `tripilot.retry.count`

单次调用细节仍以子 span 为准；汇总只服务快速定位。

### D7. 重试、熔断与降级使用事件

保持现有控制流，在决定发生的位置增加低基数事件：

- `retry`：`component`、`reason`、`attempt`
- `circuit_breaker.open`：`component`、`reason`
- `degradation`：`from`、`to`、`reason`

事件不包含异常正文、限流响应体、Prompt、MCP 参数或结果。LangGraph 校验错误只记录错误数量，不记录具体反馈文本。

### D8. 错误分类与异常记录

新增集中 classifier，把异常或已知返回状态映射为：`validation`、`queue`、`worker_cancelled`、`llm_timeout`、`llm_rate_limited`、`llm_provider`、`llm_invalid_response`、`mcp_timeout`、`mcp_rate_limited`、`mcp_transport`、`database`、`redis`、`internal`。

失败 span 设置 OTel `error.type` 和 ERROR status。外部边界默认不调用会包含 message/stacktrace 的通用 `record_exception`；只记录异常类名经过分类后的值。现有领域异常和 HTTP error code 不变。

### D9. 敏感信息边界

新增 telemetry helper 的公开 API 只接受白名单字段，不接受任意 request、message、Prompt、tool arguments 或 response body。具体约束：

- HTTP：不采集 body、Cookie、Authorization 或自定义敏感 headers。
- LiteLLM：不采集 `messages`、completion content 或 provider 原始响应。
- MCP：只记录工具名、耗时、结果状态与重试信息；移除成功日志中的结果 preview；异常观测不记录含 key 的 URL 或远端 body。
- SQL：不采集 bind 参数。
- 身份：不记录 `user_id`、邮箱、JWT；只记录 `trip.id`。

`ConsoleEmailSender` 不在本 change 的文件与测试范围内。

### D10. 本地 Jaeger 仅作验收后端

Docker Compose 增加 `observability` profile 下的 Jaeger all-in-one，接收 OTLP/HTTP 并提供 UI。它使用临时内存存储，容器重启后数据丢失；不随默认 `dev-db` 启动。

生产只约定 OTLP endpoint。Jaeger + OpenSearch、Tempo 或云平台的选择、认证、保留策略和扩缩容由后续部署设计决定。

## 5. File-level Design

预计新增或修改：

- `backend/pyproject.toml`、`backend/uv.lock`：OTel SDK、OTLP exporter、FastAPI/SQLAlchemy instrumentation。
- `backend/src/infrastructure/observability/`：初始化、传播 helper、生成汇总、错误分类与安全属性常量。
- `backend/src/infrastructure/config.py`、`backend/.env.example`：启用、endpoint、环境与采样配置。
- `backend/src/presentation/app.py`：API tracing 初始化、instrumentation、trace header middleware。
- `backend/src/presentation/routes/trips.py`：trip 属性和 SSE delivery link。
- `backend/src/domain/interfaces/job_queue.py`、`backend/src/infrastructure/jobs/queue.py`、`tasks.py`、`worker.py`：ARQ context 传播与 Worker span。
- `backend/src/infrastructure/jobs/publisher.py`：Redis publish span 与 carrier。
- `backend/src/application/use_cases/trip_use_cases.py`：生成根阶段、持久化与状态发布结果。
- `backend/src/infrastructure/llm/client.py`、`graph.py`、`mcp_bridge.py`、`cover_image.py`：GenAI/MCP spans、统计、重试、熔断和降级事件。
- `backend/src/infrastructure/persistence/database.py`：SQLAlchemy instrumentation 所需 engine 接线。
- `backend/docker-compose.yml`、`Makefile`：可选本地 Jaeger 启动命令。
- `backend/tests/unit/infrastructure/`、`backend/tests/unit/application/`、`backend/tests/unit/presentation/`：新增行为测试。

实现时若官方 instrumentation 可在 app 初始化处直接取得 engine，则不修改 database 模块；若无需 domain interface 变化，则保持 `JobQueue` 签名不变，让 carrier 完全留在基础设施实现。以最小改动为准。

## 6. Testing Strategy

- 使用 in-memory span exporter 验证 span tree、属性、状态与事件，不连接真实 OTLP 后端。
- 先写失败测试，覆盖 HTTP trace header、ARQ inject/extract、Worker parent、Redis carrier、SSE link。
- LiteLLM fake response 覆盖模型、Token、finish reason、成本可用/不可用与汇总。
- MCP fake session 覆盖工具名、调用计数、重试、熔断、降级及敏感内容缺失。
- 用哨兵密钥、JWT、Cookie、Prompt 和工具结果扫描已导出的 span/events，证明这些值不存在。
- 回归运行后端完整 pytest、Ruff、BasedPyright；Docker Compose config 验证 Jaeger profile。
- 本地人工验收：启动 Jaeger，创建一次行程，用 response trace ID 和 span tag `trip.id` 分别查询。

## 7. Acceptance Mapping

- trace 连续性：HTTP → enqueue → Worker 共用 trace ID，测试 parent relationship。
- 完整阶段：关键 span 名称集合断言。
- 关联查询：response header 和所有关键行程 span 的 `trip.id` 断言。
- 使用量：模型与汇总 span 的 usage/count/cost 断言。
- 异常行为：重试、熔断、降级事件与 `error.type` 断言。
- SSE：Redis carrier 与 delivery link 断言。
- 安全：敏感哨兵值在导出 span、attributes、events 中全量不存在。
- fail-open：无 exporter、exporter 抛错或无上下文时业务测试仍通过。

