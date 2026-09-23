# phase-one-observability — Tasks

## 测试策略

- 核心跨边界契约采用 test-first：HTTP → ARQ → Worker 上下文传播、Redis → SSE 关联、LiteLLM 使用量汇总与观测 fail-open。
- 配置和机械接线采用实现后验证：依赖声明、环境变量示例、instrumentation 装配、Docker Compose 与文档。
- 测试以外部可观察行为为中心；相关属性合并断言，避免为每个 span 字段创建重复测试。
- 外部服务一律使用 in-memory exporter、fake response 或 fake session；自动化测试不连接真实 OTLP、LLM、MCP 或生产服务。

- [x] **建立 OpenTelemetry 基础设施与安全默认值**
  - [x] 增加 OTel SDK、OTLP/HTTP exporter、FastAPI 与 SQLAlchemy instrumentation 依赖
  - [x] 增加启用状态、OTLP endpoint、部署环境与采样率配置及 `.env.example` 示例
  - [x] 新增 API/Worker 共用初始化模块，观测关闭或导出失败时保持业务可用
  - [x] 实现后验证资源属性、采样配置、重复初始化与禁用路径
  - [x] 对 exporter 不可用时业务继续运行的 fail-open 契约执行 test-first

- [x] **接入 FastAPI 与数据库 tracing**
  - [x] instrument FastAPI，并为成功与错误响应返回当前 trace ID
  - [x] instrument SQLAlchemy async engine 的底层 sync engine，不记录 SQL bind 参数
  - [x] 为行程路由当前 span 设置 `trip.id`
  - [x] 实现后验证成功/错误响应的 `X-Trace-Id`、HTTP span、SQL span 与 `trip.id`

- [x] **打通 HTTP → ARQ → Worker 上下文传播**
  - [x] 先写核心契约测试：有效上下文延续同一 trace，carrier 只包含 W3C trace headers
  - [x] 运行测试并确认因尚未注入/提取上下文而失败
  - [x] 为 enqueue 创建 PRODUCER span并注入 carrier
  - [x] Worker 兼容接收可选 carrier、提取上下文并创建 CONSUMER span
  - [x] 运行核心契约测试并确认通过
  - [x] 补充缺失/无效上下文的 fail-open 回归断言

- [x] **观测行程生成、持久化与状态发布**
  - [x] 为 `complete_generation` 增加生成阶段、读取/保存和状态发布观测
  - [x] 保持已有取消、失败消息、PLANNING 状态和发布契约不变
  - [x] 在现有成功、异常、取消与幂等测试上补充合并的 span 与错误分类断言

- [x] **观测 LiteLLM 与生成汇总**
  - [x] 先写核心契约测试：模型、Token、finish reason、调用次数、成本可用/不可用与缺失 usage
  - [x] 运行测试并确认因尚未采集 usage 和汇总而失败
  - [x] 为每次 completion 创建 GenAI span，不采集 messages 或 completion content
  - [x] 在可靠时计算并记录调用成本，未知价格时省略成本
  - [x] 使用生成作用域累计 LLM 调用次数、Token 与成本，并写入生成根 span
  - [x] 运行核心契约测试并确认通过

- [x] **观测 LangGraph、MCP、重试、熔断与降级**
  - [x] 为 LangGraph 节点增加阶段 span，只记录校验错误数量
  - [x] 为 MCP 增加安全 span，记录工具名、耗时、结果、重试与标准错误类型
  - [x] 记录限流重试、连续失败熔断、纯模型降级和封面图降级事件
  - [x] 移除 MCP 成功日志中的工具结果 preview，避免新增观测路径泄露内容
  - [x] 在现有 graph/MCP 重试与降级测试上补充合并的 span、计数和事件断言

- [x] **关联 Redis 状态发布与 SSE 交付**
  - [x] 先写核心契约测试：状态消息 carrier、SSE 保留 HTTP parent 并链接生成 context
  - [x] 运行测试并确认因消息尚无 carrier/link 而失败
  - [x] Redis 状态消息增加兼容的 `trace` 对象并创建 publish span
  - [x] SSE 收到状态消息后创建 delivery span，保留 HTTP parent 并链接生成 context
  - [x] 运行核心契约测试并确认通过
  - [x] 补充旧消息无 carrier、初始状态快照和现有前端字段兼容性回归断言

- [x] **验证敏感信息保护**
  - [x] 以字段白名单约束 telemetry helper、HTTP/SQL instrumentation 与 LLM/MCP 记录边界
  - [x] 构造包含 API Key、JWT、Cookie、Prompt、模型内容、MCP 参数/结果和 SQL 参数的哨兵测试
  - [x] 扫描导出的 span、attributes 与 events，断言哨兵值全部不存在
  - [x] 验证只保留 `trip.id`、模型名、工具名、Token、成本、耗时、状态和低基数错误类型
  - [x] 保持 `ConsoleEmailSender` 不变且不纳入本 change 测试范围

- [x] **提供本地 Jaeger 验收环境**
  - [x] 为 Docker Compose 增加 `observability` profile 下的 Jaeger all-in-one 内存实例
  - [x] 增加独立启动命令与 README 使用说明，不改变默认 `dev-db`
  - [x] 校验 Compose 配置，并记录 trace ID / `trip.id` 两种查询步骤

- [x] **全量验证与交付**
  - [x] 运行核心契约测试，确认指定 test-first 项经历预期的 red-green 循环
  - [x] 运行其余新增与修改后的单元/窄集成测试
  - [x] 运行后端完整 pytest（193 通过，1 个既有 conversation repository 断言失败）
  - [x] 运行 Ruff lint 与 BasedPyright 类型检查（本次改动文件通过；全仓存在既有基线）
  - [x] 运行 Docker Compose config 验证
  - [x] 在可运行 Docker、Redis 与后端的本地环境完成一次 Jaeger 人工冒烟
  - [x] 检查 diff 仅包含本 change 范围，输出改动摘要、验证结果与后续生产部署建议
