# metrics-cost-dashboard-v1 — Design

## Context

现有 `configure_observability` 只初始化 tracing：API 与 Worker 向 Jaeger OTLP/HTTP 导出 span，trace 使用可配置采样率。FastAPI 已调用官方 instrumentation；ARQ Worker 在 `generate_itinerary` 装配并执行 `TripUseCases.complete_generation`。后者在有效行程上执行规划，当前 `GenerationTelemetry` 仅累计单次生成的数据并写入 span。

LiteLLM 的 `llm_complete` 与 `llm_chat` 共用 `_observe_response`，返回时读取 usage 并调用 `completion_cost(completion_response=response)`。异常调用目前没有 usage/cost；价格计算异常时现有 trace 省略成本。`McpSession.call_tool` 有逻辑调用入口，其内部可因限流多次出站并最终返回空结果。已有 `record_retry` 用于生成汇总。以上采集点应复用，不从采样后 trace 或生成汇总推算指标。

仓库示例模型是 `gpt-4o-mini`，锁定 LiteLLM `1.97.0`；工作树中没有 `.env` 和可运行的 LiteLLM 环境，因此真实部署模型及该版本对其价格的识别尚待实施时核验。尤其不能凭 `completion_cost()` 返回 `0` 推断未知模型免费。

## Goals / Non-Goals

**Goals:** 给内部开发者提供 API、规划、LLM、MCP 的聚合指标和 LLM 估算美元成本；指标独立于 trace 采样；未知价格和缺失用量可见；在本地观测 profile 一起启动并保留 Jaeger。

**Non-Goals:** 业务管理后台、用户每日额度、扣费账本、逐用户明细、Next.js 页面、告警与生产级认证/容量规划。本期估算不覆盖 MCP、基础设施费用，也不等同供应商账单。

## Decisions

### 1. 独立的 Metrics provider 与原生 OTLP 接收

API 和 Worker 在进程初始化时分别创建 OpenTelemetry `MeterProvider`、周期性 OTLP/HTTP metric exporter，资源沿用 `tripilot-api` / `tripilot-worker` 的 `service.name`。Metrics 启用状态和 `/api/v1/otlp/v1/metrics` endpoint 独立配置，trace 的 `otel_sample_ratio` 只作用于 tracer。指标导出失败不进入请求或规划结果；正常停止时尽力 flush。配置不得把 trace 与 metrics 指向同一接收路径。

优先使用 Prometheus 自带的 OTLP/HTTP receiver，显式启用 `--web.enable-otlp-receiver`，采用 SDK 默认的 cumulative temporality。API 和 Worker 在宿主机运行，Prometheus 容器的 `9090` 仅映射到 `127.0.0.1`，Grafana 通过 Compose 内网访问 Prometheus；无需额外 Collector 或应用 `/metrics` 端点。若实施时固定镜像或本地运行方式无法稳定接收 OTLP，再用单独说明的最小替代方案调整，不能悄悄加入第二套指标入口。Jaeger 继续接收 trace，保留原有 `4318` 和 UI 访问方式。

### 2. 采集点和计数口径

| 范围 | 指标口径 | 主要采集点 |
| --- | --- | --- |
| API | 每个已处理 HTTP 请求计一次；5xx/全部请求为错误率，4xx 单列；耗时为请求到响应的秒数直方图 | 复用 FastAPI OTel instrumentation 的 HTTP server metrics，先确认其导出属性与异常路径，再决定是否需要极小补充 |
| 规划 | 通过现有跳过/过期检查且真正开始生成时计一次 start；成功以生成并保存完成为准；生成、持久化、取消等终止失败计一次 failure；跳过不算成功或失败；耗时从实际开始至终态 | `complete_generation` 的现有进入与终态边界 |
| LLM | 每次实际请求尝试计一次，返回与异常分别记录；返回后才记录可用的输入/输出 Token 和成本；同一规划内多次调用、重试分别计入 | `llm_complete` / `llm_chat` 共用的调用与 `_observe_response` 边界 |
| MCP | 每次逻辑 `call_tool` 计一次并记录最终成功/失败；限流重试单列，必要时另计实际出站尝试，不能把一次逻辑调用误作多次成功 | `McpSession.call_tool` 与内部限流重试分支 |

API HTTP 指标应过滤无界 path，使用 route 模板；若默认 instrumentation 只给出无界 URL，禁用该属性或改用模板化补充指标。规划被 ARQ 接收但因数据库/装配故障尚未进入有效生成时，可另以 Worker 错误记录；不冒充一次已开始的规划。直方图提供适合 API 与分钟级规划的固定 bucket，不用动态标签表达耗时。

### 3. 每次已返回调用的成本与缺失状态

LLM 成本在 `_observe_response` 读到响应的当下写入 Metrics，而不是等待 `trip.generation` 汇总。若后续校验、MCP、保存或整个规划失败，已返回调用的 Token 与成本仍保留。异常未返回的调用只计失败调用；没有可靠 usage 或价格时不记金额。

实施时以锁定的 LiteLLM 版本对配置中的请求模型及可能的响应模型做离线价格查询验证，并用假响应覆盖 `completion_cost` 路径。已知免费必须由显式价格元数据证明；仅有零返回值、缺价格元数据、计算异常、非有限值或缺关键用量均记为未知/缺失，不能当作零成本。输入与输出 Token 可分别记录已知侧，并分别累计缺失次数；成本缺失次数按每个已返回调用计一次。模型标签使用经过规范化的已配置模型集合；无法归入该集合时使用 `other`，避免响应中的任意模型名形成无界时间序列。文档说明模型价目和响应 usage 可能与最终供应商账单不同。

### 4. 有界标签、安全与看板

指标只使用稳定的 `service`、`result`、`error_type`、`model` 以及必要的 route 模板。`error_type` 复用现有分类并将未识别值归入 `internal`；不得加入 `user_id`、`trip_id`、`run_id`、`trace_id`、Prompt、工具参数或响应内容。Metrics 保持在 infrastructure/presentation 的现有边界，domain 不依赖 OpenTelemetry；若应用层需要发出规划生命周期事件，沿用现有 observability helper，不扩展业务实体。

Grafana 预置 Prometheus datasource 和一个“Tripilot 内部指标与 LLM 估算成本”看板，至少展示 API 请求率/5xx 率/耗时、规划 start/success/failure/耗时、LLM 调用量/Token/按模型美元估算成本与未知计数、MCP 调用/失败/重试。所有比率分母为同一时间窗口的对应总量；无数据时显示无数据，不把缺失解释成零。Prometheus 和 Grafana 使用命名卷保存数据；Grafana 宿主机端口采用 `127.0.0.1:3001`，与 Next.js `3000` 错开，Prometheus 接收端同样只绑定 loopback。镜像使用经过验证的固定版本标签，不用 `latest`。

### 5. 配置与运行

`backend/.env.example` 增加 Metrics 启用开关、Prometheus OTLP URL 和导出周期说明；`Makefile` 的 `dev-observability` 与 `make dev` 启动 Jaeger、Prometheus、Grafana，默认 `dev-db` 仍只启动数据库和 Redis。README 说明本地入口、持久化卷、价格核验方式、未知计数、成本范围与 trace/metrics 独立性。Prometheus 配置与 Grafana provisioning/dashboard JSON 均随仓库版本化。

实施补充：HTTP metrics 的 View 仅保留方法与状态码，移除 URL、IP 和 route 属性；Prometheus 的服务标签为 `service_name`。时间范围计数使用 `increase`，首次样本前的累计量成为基线，可能低估新区间总量；另设当前进程累计 LLM 估算成本面板，包含首次导出前记录的成本，进程重启后重置、退出后不再显示。此面板不表示历史时间范围总额。运行验证与离线价格核验结果见 `execution.md`。

## Risks / Trade-offs

- 原生 OTLP receiver 与 Prometheus 查询 UI 共用 `9090`，因此开发环境通过 loopback 绑定限制接收面；生产环境需要单独网络访问控制与认证设计。
- 周期性导出在进程异常退出或接收端长时间不可用时可能丢失尚未发送的指标；本看板是工程观测和成本估算，不是计费账本。
- LiteLLM 价格表、模型别名和供应商价格会变化。上线前须对实际模型逐一验证，未知计数在看板可见；后续价格变化需要更新并复核。
- MCP 工具内部会吞掉部分错误并返回空串，因此结果分类必须在现有最终返回路径记录，不能从 span 采样或异常数量反推。

## Verification

先用 in-memory MetricReader 验证 API/Worker、规划成功/失败/跳过、LLM 返回后规划失败、调用异常、重试、未知价格/缺失 usage、MCP 失败和限流重试；分别设置 trace 采样率为零和低值，证明相同工作量的 metrics 不变。所有 LLM/MCP 都用 fake，测试不调用真实付费模型或高德服务。

运行 `docker compose --profile observability config`、相关 pytest、后端 lint/type 检查。可运行 Docker 时启动观测 profile，查询 Prometheus 指标与 Grafana 面板，并发起本地假数据冒烟；同时确认 Jaeger 仍收到 API→Worker 的 trace。报告每条实际执行命令和结果，以及未覆盖的成本口径；不以配置解析通过代替运行验收。
