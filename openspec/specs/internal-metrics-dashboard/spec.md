# internal-metrics-dashboard Specification

## Purpose
为内部开发者提供独立于 trace 采样的 API、规划、LLM 与 MCP 聚合指标，以及注明估算口径和缺失情况的 LLM 成本看板。使用 OpenTelemetry Metrics、Prometheus 与 Grafana，保留 Jaeger，不提供用户扣费或账单能力。

## Requirements

### Requirement: 独立记录 API 与规划运行指标

系统应当为 API 请求和实际执行的规划任务记录数量、结果及耗时。API 错误率应当明确以 5xx 请求占全部请求的比例计算，4xx 应当可单独查看。规划跳过或过期任务不得计作成功或失败。指标总量不得从抽样 trace 推导；trace 采样关闭或降低时，同样的请求与任务仍应产生相同的指标计数。

#### Scenario: API 请求与规划成功

- **WHEN** API 处理请求，Worker 完成一次有效规划并保存结果
- **THEN** 看板能展示对应请求、规划开始与成功次数以及耗时

#### Scenario: 规划失败或取消

- **WHEN** 一次已开始的规划因生成、保存失败或取消而终止
- **THEN** 系统只记录一次规划失败和一次耗时，不将该任务记为成功

#### Scenario: 降低 trace 采样

- **WHEN** trace 采样率为零或低于百分之百
- **THEN** API 与规划指标仍按实际执行记录，不随可见 trace 数量减少

### Requirement: 记录 LLM 调用、用量与估算成本

系统应当按调用记录 LLM 成功与失败次数，并按有界模型维度汇总已知的输入 Token、输出 Token 和美元估算成本。每次调用返回时就应当保留其已知用量和成本，即使后续规划失败。缺少用量、价格未知或成本无法可靠计算时，应当显示相应缺失计数，不得以零金额冒充未知成本。看板应当明确称为“LLM 估算成本”，说明其不等于供应商账单且不包括 MCP 和基础设施费用。

#### Scenario: 多次调用后规划失败

- **WHEN** 规划中的两次 LLM 调用已返回，之后规划失败
- **THEN** 看板仍计入两次调用及各自可识别的 Token 与估算成本

#### Scenario: 调用失败后重试成功

- **WHEN** 一次 LLM 调用未返回而后续重试返回
- **THEN** 看板显示失败与成功两次调用尝试，只为已返回且数据可靠的调用记录用量和成本

#### Scenario: 价格或用量未知

- **WHEN** 模型价格无法确认、成本计算失败，或响应缺少输入/输出用量
- **THEN** 看板能分别看到未知成本与缺失用量的次数，未知部分不被累加为零成本

### Requirement: 记录 MCP 工具调用与失败

系统应当展示 MCP 逻辑工具调用的成功、失败和限流重试情况。一次逻辑调用内部的多次出站尝试不得重复计为多次逻辑成功；最终返回空结果或降级应当按既定结果口径显示。

#### Scenario: 限流后重试成功

- **WHEN** 一次 MCP 工具调用限流后重试成功
- **THEN** 看板记录一次成功的逻辑调用和发生的重试次数

#### Scenario: 工具失败并降级

- **WHEN** MCP 工具最终失败或返回不可用结果，规划转为模型兜底
- **THEN** 看板记录工具失败，规划业务结果仍按实际终态分别统计

### Requirement: 提供安全且可持续查询的内部看板

系统应当提供可随现有开发观测环境启动的 Prometheus 存储和 Grafana 内部看板，保留 Jaeger 链路查询。Prometheus 与 Grafana 数据应当在容器重启后保留；指标接收端不得无保护地映射到公网，Grafana 宿主机端口不得占用 Next.js 的 `3000`。指标标签应当只包含有界技术维度，不得包含用户、行程、运行或链路标识，也不得包含 Prompt 或工具内容。

#### Scenario: 启动开发观测环境

- **WHEN** 开发者启动 observability 环境并运行 API 与 Worker
- **THEN** Grafana 能查询 API、规划、LLM 和 MCP 指标，Jaeger 仍能查询 trace

#### Scenario: 容器重启

- **WHEN** Prometheus 或 Grafana 容器重启
- **THEN** 已持久化的指标数据与已配置看板仍可查看

#### Scenario: 检查指标标签与监听地址

- **WHEN** 开发者检查采集到的时间序列和 Compose 端口映射
- **THEN** 标签中没有用户或单次执行标识，指标接收端仅在宿主机 loopback 可访问
