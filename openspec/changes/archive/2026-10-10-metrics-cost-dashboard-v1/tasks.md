# metrics-cost-dashboard-v1 — Tasks

## 1. 指标基础设施与开发环境

- [x] 1.1 先用 in-memory MetricReader 写测试，证明 API 与 Worker 的 meter 具有各自服务资源、重复初始化安全，trace 采样为零时仍记录指标；再实现独立 Metrics provider、OTLP/HTTP 导出与关闭时 flush。
- [x] 1.2 给 Prometheus 原生 OTLP/HTTP receiver 和 Grafana 增加固定版本 Compose 服务、loopback 端口、持久化卷、Prometheus 配置与 Grafana provisioning；保留 Jaeger，并用 `docker compose --profile observability config` 校验。
- [x] 1.3 更新 `backend/.env.example`、`Makefile` 和 README，说明 Metrics 开关、endpoint、启动方式、持久化、成本估算及未知计数。

## 2. API 与规划任务指标

- [x] 2.1 核对现有 FastAPI instrumentation 的 HTTP metrics、route 模板、5xx 与异常响应口径；对缺口写失败测试，仅在必要时添加补充采集，避免双计数。
- [x] 2.2 为规划开始、成功、失败、跳过与耗时写成功/异常/取消/保存失败测试；在现有 `complete_generation` 边界添加最小指标调用，确保每个终态只计一次且失败不改变原业务结果。

## 3. LLM 与 MCP 指标及成本核验

- [x] 3.1 离线核验锁定 LiteLLM 对配置请求模型和响应模型的价格识别，明确已知免费与未知价格的判定；用 fake response 写返回后规划失败、调用异常、重试、缺用量、未知价格和计算返回异常值的失败测试。
- [x] 3.2 在共用 LLM 调用边界记录调用结果、已知 Token、可确认的估算成本和缺失计数；对模型标签做有界归一，不改变现有 `GenerationTelemetry` 与 trace 语义。
- [x] 3.3 用 fake MCP session 写成功、空结果、超时/传输失败与限流重试测试；在逻辑 `call_tool` 和现有重试边界记录调用结果与重试次数，避免双计数。

## 4. 看板与交付验证

- [x] 4.1 版本化 Grafana 看板：API 请求量/5xx 率/耗时，规划开始/成功/失败/耗时，LLM 调用/Token/按模型美元估算成本及未知计数，MCP 调用/失败/重试；核对 PromQL 指标名和各比率分母。
- [x] 4.2 运行相关 pytest、后端 lint/type 检查、Compose config 和 OpenSpec 校验；可运行 Docker 时验证 Prometheus 接收、Grafana 查询、卷重启持久化及 Jaeger 原有 trace。
- [x] 4.3 审核时间序列标签没有用户、行程、run、trace、Prompt 或工具内容，核对 diff 仅涉及本 change；向用户报告实际命令、结果、成本未覆盖范围，提交前等待用户同意。
