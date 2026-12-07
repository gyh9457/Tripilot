# 本地可观测性：链路、指标与 LLM 估算成本

API 与 Worker 使用独立的 OpenTelemetry trace 与 metrics provider。`make dev` 默认启用两者；单独启动 API/Worker 时从 `backend/.env` 读取开关。trace 发往 Jaeger，metrics 通过 Prometheus 原生 OTLP/HTTP receiver 接收，不需要额外 Collector。降低 `OTEL_SAMPLE_RATIO` 不会降低指标计数。

## 启动本地观测栈

```bash
make dev-observability # 启动 Jaeger、Prometheus、Grafana
```

已有 `backend/.env` 如缺少 metrics 配置，可参考以下默认值补充：

```env
OTEL_ENABLED=true
OTEL_EXPORTER_OTLP_ENDPOINT=http://localhost:4318/v1/traces
OTEL_METRICS_ENABLED=true
OTEL_EXPORTER_OTLP_METRICS_ENDPOINT=http://localhost:9090/api/v1/otlp/v1/metrics
OTEL_METRIC_EXPORT_INTERVAL=15000
```

## 本地访问入口

- **Jaeger**（`http://localhost:16686`）：使用响应头 `X-Trace-Id` 打开 trace，或在 Search 页按 `trip.id=<trip_id>` 查询。
- **Prometheus**（`http://localhost:9090`）：查询 OTLP 接收到的指标，宿主机仅绑定 `127.0.0.1:9090`。
- **Grafana 指标看板**（`http://localhost:3001/d/tripilot-internal-metrics`）：宿主机仅绑定 `127.0.0.1:3001`，首次使用默认 `admin` / `admin` 登录并更改密码。Prometheus datasource 和看板自动加载。

## 指标与成本估算口径

- **看板覆盖范围**：按 API/Worker 服务汇总 API 请求率、5xx 占比、4xx 数量和耗时，规划开始/终态与耗时，LLM 调用尝试、输入/输出 Token、模型估算美元成本、未知成本与缺失用量，以及 MCP 逻辑调用、失败、重试与耗时。
- **窗口与初始基线**：数量和成本使用所选时间范围的 counter 增量，速率与分位数使用同一滚动窗口；新序列需要至少两次导出才能计算增量或速率。首次导出前已累计的调用和成本作为初始基线，通常不会计入 `increase`，因此新进程/新标签序列的区间总量可能低估。另有“当前进程累计估算成本”面板，包含首次导出前的已记录成本，进程重启后重置、退出进程不再显示，不代表所选时间范围的历史总额。无数据或没有可计算分母时显示无数据，不将缺失解释为零。服务资源 `service.name` 在 Prometheus 中映射为 `service_name`，查询汇总掉进程 instance。
- **LLM 估算成本边界**：只包含响应返回后、用量和模型价格均可确认的调用，即使随后规划失败也保留。未知价格、计算失败或缺关键用量的调用不累加金额，需结合“未知成本”与“缺失用量”面板解读。成本依据锁定 LiteLLM 版本的模型价目与响应 usage，可能与最终供应商账单不同，不包括 MCP、基础设施或无法确认的调用费用。部署前应在本地用实际配置模型查询 LiteLLM `get_model_info(model=...)` 核对单价，并用假响应验证 `completion_cost`；零计算结果不能单独证明模型免费，缺少价格元数据应视为未知。
- **持久化与保留**：Prometheus 的 `prometheus_data` 与 Grafana 的 `grafana_data` 命名卷保存历史指标和 Grafana 状态，普通停止/重启保留数据；`docker compose down -v` 会删除这些卷及数据库卷。Prometheus 默认保留 15 天；Jaeger 使用内存存储，重启后 trace 丢失。指标按周期导出（默认 15 秒），进程异常退出可能丢失尚未导出的数据，因此看板不能用作计费账本。
- **隐私与标签基数控制**：模型标签取规范化后的配置 `LLM_MODEL`，其他请求模型统一归为 `other`，不直接采用任意响应模型名。指标只使用服务、模型、结果、错误分类等有界技术维度，不包含用户/行程/run/trace 标识或 Prompt、工具参数和响应内容。会话轮次与生成 span 提供 `tripilot.context.history_used`、`message_count`、`trip_included`、`truncated`、`character_count` 和 `redaction_count` 等布尔/数值属性，不记录 Prompt、消息正文、行程全文或认证信息。
