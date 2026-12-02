# end-to-end-observability Specification

## Purpose

为一次行程创建和异步生成建立可关联、可计时、可安全查询的端到端观测能力。运维人员应当能够使用 `trace_id` 查看单次完整生成链路，或使用 `trip_id` 找到相关生成与状态交付链路，同时避免把认证凭据、用户内容和外部工具数据写入观测系统。

## Requirements

### Requirement: 行程创建与异步生成保持链路连续

系统 MUST 在 HTTP 行程创建、任务入队和 Worker 处理之间传播标准链路上下文，使单次行程创建触发的异步生成能够作为同一条 trace 被查看。上下文缺失或无效时，Worker 应当安全地开始一条新 trace，不得阻断任务执行。

#### Scenario: HTTP 请求触发行程生成

- **WHEN** 已采样的行程创建请求成功入队并由 Worker 处理
- **THEN** HTTP、任务入队和 Worker 处理记录共享同一 `trace_id`，且能够显示正确的生产者与消费者关系

#### Scenario: Worker 收到无效上下文

- **WHEN** Worker 收到缺失或无效的链路上下文
- **THEN** Worker 仍执行任务并创建新的有效 trace，不因观测数据错误导致业务失败

### Requirement: 支持按 trace_id 与 trip_id 关联查询

系统 MUST 为可用的 HTTP 响应返回当前 `trace_id`，并在行程相关的关键观测记录上附加 `trip.id`。观测后端应当能够按 `trace_id` 打开完整链路，并能够按 `trip.id` 检索生成和状态交付记录。

#### Scenario: 用户提供 trace_id 排障

- **WHEN** 运维人员取得行程创建响应中的 `X-Trace-Id`
- **THEN** 能够在观测后端打开包含 HTTP、入队、Worker 与生成阶段的 trace

#### Scenario: 用户只提供 trip_id 排障

- **WHEN** 运维人员使用一个已生成或生成失败的 `trip_id` 查询
- **THEN** 能够找到该行程的生成 trace 及相关状态交付 trace

### Requirement: 记录生成链路关键阶段

系统 MUST 记录 FastAPI 请求、ARQ 入队、Worker 处理、LangGraph 生成与校验、LiteLLM 调用、MCP 工具调用、数据库持久化、Redis 状态发布和 SSE 状态交付的耗时与结果。观测故障不得改变这些阶段的业务结果。

#### Scenario: 成功生成行程

- **WHEN** 一次行程成功生成并发布完成状态
- **THEN** trace 中能够区分各关键阶段及其耗时，并显示从请求到状态发布的父子或链接关系

#### Scenario: 观测后端不可用

- **WHEN** OTLP 接收端不可达或导出失败
- **THEN** 行程创建和生成继续按原业务契约执行，不因观测导出失败而返回错误

#### Scenario: 分块返回的规划模型输出

- **WHEN** 模型通过流返回整程行程或局部修改候选
- **THEN** 模型调用记录请求开始、首段非空正文、首个完整且可展示的候选以及正常流结束
- **AND** 工具调用、推理字段和空白块不计作正文，缺失的节点保持缺失
- **AND** 同一规划操作的 Worker 记录首次成功发布草稿和持久化结果的时间点

### Requirement: 记录模型使用量与调用统计

系统 MUST 为每次模型调用记录请求模型、响应模型、输入 Token、输出 Token、结束原因与耗时；当调用结果能够可靠计算成本时记录美元成本。每次行程生成还应当记录 LLM 调用次数、MCP 调用次数、Token 合计和可用的成本合计。缺失的 Token 或成本数据应当省略，不得以零值冒充真实结果。

#### Scenario: 模型返回完整 usage

- **WHEN** 模型响应包含模型、Token 与结束原因信息
- **THEN** 对应调用记录包含这些属性，生成汇总包含正确的调用次数和 Token 合计

#### Scenario: 成本不可计算

- **WHEN** 当前模型或响应无法可靠计算调用成本
- **THEN** 系统省略成本属性，同时保留其他可用观测信息

### Requirement: 记录重试、熔断与降级路径

系统 MUST 记录现有 LangGraph 校验重试、MCP 限流重试、连续无结果熔断、MCP 不可用时纯模型降级以及封面图补取失败降级。记录应当包含低基数原因与次数，不得包含完整异常响应、Prompt、工具参数或工具结果。

#### Scenario: MCP 限流后重试

- **WHEN** MCP 调用因限流执行退避重试
- **THEN** 对应链路记录标准错误类型、重试序号和最终结果

#### Scenario: MCP 熔断并降级

- **WHEN** 连续工具调用无有效结果触发熔断并改用纯模型收尾
- **THEN** 生成链路记录熔断原因和降级路径，且原有业务行为保持不变

### Requirement: 使用标准化错误类型

系统 MUST 使用稳定、低基数的错误类型区分校验、队列、Worker 取消、模型超时、模型限流、模型服务错误、模型响应无效、MCP 超时、MCP 限流、MCP 传输、数据库、Redis 与内部错误。错误分类不得替换现有领域错误码或改变面向用户的 HTTP 契约。

#### Scenario: 外部调用失败

- **WHEN** LiteLLM、MCP、数据库或 Redis 操作失败
- **THEN** 对应 span 标记失败并记录标准错误类型，同时保留既有错误处理或降级行为

### Requirement: Redis 与 SSE 状态可关联

系统 MUST 在不破坏现有状态消息字段的前提下，为 Redis 状态消息携带生成上下文。SSE 交付记录应当与状态产生链路建立关联，同时保留 SSE HTTP 请求自身的上下文。

#### Scenario: Worker 发布生成完成状态

- **WHEN** Worker 发布状态且 SSE 订阅端收到该消息
- **THEN** Redis 发布和 SSE 交付能够关联到产生状态的生成 trace，现有前端仍能解析状态消息

### Requirement: 默认不采集敏感内容

系统新增的观测能力 MUST NOT 记录 API Key、JWT、Cookie、Authorization、密码、重置 Token、完整 Prompt、对话正文、模型完整输出、MCP 参数、MCP 结果、SQL 参数或用户标识。允许记录低敏感度的技术元数据，包括 `trip_id`、模型名、工具名、Token 数、成本、耗时、状态与标准错误类型。

#### Scenario: 模型与工具调用被观测

- **WHEN** 系统记录 LiteLLM 或 MCP 调用
- **THEN** 观测数据包含调用元数据但不包含 Prompt、消息正文、工具参数、工具结果或服务凭据

#### Scenario: HTTP 请求携带认证信息

- **WHEN** 请求包含 JWT Cookie 或 Authorization header
- **THEN** span、事件和新增结构化日志均不包含其名称对应的值

### Requirement: 观测能力可配置且供应商中立

系统 MUST 通过标准 OTLP 导出 trace，并允许配置启用状态、接收端、服务名和采样率。未启用时不得尝试导出；更换兼容 OTLP 的观测后端不得要求修改业务埋点。

#### Scenario: 本地启用观测

- **WHEN** 开发者启用观测并配置本地 OTLP 接收端
- **THEN** API 与 Worker 的 trace 可在本地查看器中查询

#### Scenario: 禁用观测

- **WHEN** 观测功能被显式禁用
- **THEN** API 与 Worker 不导出 trace，业务功能保持不变

### Requirement: 安全记录会话上下文使用情况

系统应当在需求解析与行程生成相关 trace 中记录是否使用历史、纳入的消息数量、是否包含当前行程、是否裁剪及安全的上下文长度统计。span、event 与新增日志不得包含 Prompt、会话正文、完整行程、工具结果、邮箱、JWT、Cookie 或用户身份信息。新增统计不得破坏现有 trace 传播与生成阶段观测。

#### Scenario: 使用已裁剪的会话上下文

- **WHEN** 行程生成使用了超过预算的会话历史
- **THEN** trace 可见历史已使用、消息数量和裁剪状态，但不可见历史正文

#### Scenario: 基于已有行程修改

- **WHEN** 生成使用当前 Trip 作为基线
- **THEN** trace 可见包含当前行程的布尔统计，但不可见方案内容

#### Scenario: 敏感信息保护

- **WHEN** 用户输入、历史或工具结果含邮箱、JWT 或 Cookie
- **THEN** 新增 span 属性、事件与日志均不包含这些内容
