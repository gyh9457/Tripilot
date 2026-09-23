# phase-one-observability

## Why

Tripilot 的行程生成跨越 FastAPI、PostgreSQL、ARQ、Worker、LangGraph、LiteLLM、MCP、Redis 与 SSE。当前各阶段之间没有统一关联标识，日志也无法重建异步父子关系；当生成变慢、模型或地图服务失败、Worker 被取消、状态发布异常时，无法从一个 `trip_id` 或 `trace_id` 定位完整链路与主要耗时。

第一阶段需要建立一个最小、供应商中立的观测基线：保留现有业务行为和降级策略，只增加 OpenTelemetry 链路、必要的安全结构化日志以及本地可验证的查看方式。

## What Changes

1. 为 API 与 Worker 初始化 OpenTelemetry，通过标准 OTLP 导出链路数据，并提供可关闭、可配置采样率的运行配置。
2. 在 HTTP、ARQ 入队与 Worker 执行之间传播 W3C Trace Context，使行程创建和异步生成属于同一条 trace。
3. 为行程生成、LangGraph、LiteLLM、MCP、数据库持久化、Redis 状态发布与 SSE 状态交付记录关键 span、耗时、错误和降级事件。
4. 记录模型名称、Token、可可靠计算的成本、LLM/MCP 调用次数、重试、熔断与降级路径，不采集 Prompt、消息正文、工具参数或工具结果。
5. 在 HTTP 响应中暴露 `X-Trace-Id`，并在 span 上记录可检索的 `trip.id`，支持按 trace 或行程关联排障。
6. 提供可选的本地 Jaeger all-in-one 配置，用于开发和验收；生产环境继续通过 OTLP 接入独立选择的观测平台。
7. 统一新增观测数据的错误分类与脱敏边界，并用自动化测试验证传播、关联、统计和敏感信息保护。

## Capabilities

### New Capabilities

- `end-to-end-observability`：定义行程生成全链路的 trace 传播、查询关联、关键运行指标、错误分类与安全采集契约。

## Impact

- **后端运行时**：API 与 Worker 增加 OpenTelemetry 初始化和 OTLP 导出依赖。
- **异步接口**：ARQ 任务参数增加只包含标准 trace headers 的 carrier；Worker 任务入口同步接收并恢复上下文。
- **生成链路**：在现有调用边界增加 span 与事件，不修改行程生成、重试、熔断和降级的业务决策。
- **状态流**：Redis 状态消息增加 trace carrier；现有前端所依赖的状态字段保持兼容。
- **开发环境**：Docker Compose 增加可选的 Jaeger 服务，不改变默认数据库与 Redis 启动行为。
- **数据层**：不增加业务表或数据库迁移，不把 trace 数据或 `trace_id` 写入 Tripilot PostgreSQL。

