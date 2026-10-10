# metrics-cost-dashboard-v1

## Why

Tripilot 已有贯穿 API、ARQ Worker、LangGraph、LiteLLM 与 MCP 的 OpenTelemetry trace，也能在单次生成内汇总调用、Token 和可计算的成本。但 trace 受采样影响，生成汇总随生成结束写入 span，无法准确回答一段时间内的请求量、规划失败率、工具失败率和已发生的模型成本。开发环境尚无可持续查询的指标存储与内部看板。

## What Changes

1. 为 API 与 Worker 建立独立于 trace 采样的 OpenTelemetry Metrics 导出，按有界维度记录 HTTP、规划任务、LLM 与 MCP 的数量和耗时。
2. 在每次 LLM 调用返回时记录可识别的 Token 与美元估算成本；价格或用量缺失时记录可见的缺失计数，使后续规划失败不丢失已发生的调用成本。
3. 在现有 observability 开发环境中加入固定版本的 Prometheus 与 Grafana、持久化存储、预置数据源和内部看板，继续保留 Jaeger 链路查询。
4. 提供配置说明和不访问真实付费模型或高德 MCP 的测试，验证成功、失败、重试、缺失成本及 trace 采样变化时的指标口径。

## Capabilities

### New Capabilities

- `internal-metrics-dashboard`：定义内部工程指标、LLM 估算成本、缺失数据可见性和看板的可观察行为契约。

## Impact

- **后端运行时**：API 与 Worker 增加 Metrics provider、OTLP/HTTP 导出与现有调用边界的计数和耗时采集；trace 和业务结果保持原有契约。
- **开发观测环境**：Compose observability profile 增加 Prometheus、Grafana 及持久化卷，版本化配置随仓库交付。
- **数据口径**：看板聚合服务与模型等技术维度，不新增用户成本明细、业务表或数据库迁移。
