# 实施与验收记录

日期：2026-10-10。用户已授权归档、分类提交并合并到本地 `main`；不推送远端。

## 实际实现

- API/Worker 使用独立于 tracing 的 OTel Metrics provider，原生 OTLP/HTTP 发往固定版本 Prometheus；Jaeger 保持原配置。复用 FastAPI instrumentation，不新增重复 HTTP middleware。
- 复用规划、LLM 响应、MCP 调用边界。规划保存成功即记录终态，通知失败不改变已成功的指标。取消、失败、重试均有测试。
- 每个已返回的 LLM 调用立即计入用量与可确认成本，后续规划失败不撤回。未知价格、缺用量、计算异常/非有限值、付费模型正用量却计算为零，均可见为未知。
- Grafana 共 16 个面板；Prometheus 与 Grafana 仅映射 loopback，分别持久化，Grafana 端口 3001。
- HTTP 标签只保留方法、状态码；模型标签为规范化配置模型或 `other`。未增加用户成本记录。

## 实际运行的验证

以下命令中的本机工具安装路径已替换为 `/path/to/…` 占位符。以下后端命令在 `backend/` 执行。依赖使用锁定版本；测试使用假 LLM 响应和假 MCP session，没有调用付费模型或高德 MCP。

| 命令 | 结果 |
| --- | --- |
| `uv sync --frozen --extra dev --python /path/to/python3.14` | 安装成功 |
| `.venv/bin/pytest tests/unit -q`（实施前） | 216 passed |
| `.venv/bin/pytest -q`（实施后） | 331 passed；97 条既有 httpx cookie 弃用警告 |
| `.venv/bin/ruff check src/infrastructure/observability/metrics.py tests/unit/conftest.py tests/unit/infrastructure/test_metrics.py` | All checks passed |
| `.venv/bin/basedpyright --pythonversion 3.14 src/infrastructure/observability/metrics.py src/infrastructure/llm/client.py src/presentation/app.py src/infrastructure/jobs/worker.py src/infrastructure/config.py src/application/use_cases/trip_use_cases.py src/infrastructure/llm/mcp_bridge.py tests/unit/conftest.py tests/unit/infrastructure/test_metrics.py` | 0 errors / warnings |
| `docker compose -p tripilot-metrics-ca74 --profile observability config --quiet` | 通过 |
| `docker compose -p tripilot-metrics-ca74 --profile observability up -d jaeger prometheus grafana db redis` | 固定镜像启动成功 |
| `docker compose -p tripilot-metrics-ca74 exec -T prometheus promtool check config /etc/prometheus/prometheus.yml` | SUCCESS |
| `OTEL_ENABLED=true OTEL_METRICS_ENABLED=true OTEL_SAMPLE_RATIO=1.0 .venv/bin/python /private/tmp/tripilot_metrics_smoke.py` | 实际 API 与独立 Worker 进程导出成功 |
| `.venv/bin/python /private/tmp/tripilot_metrics_verify.py` | Prometheus 精确计数/成本、Grafana datasource 与所有面板查询、Jaeger API→Worker 15 spans 通过 |
| `.venv/bin/python /private/tmp/tripilot_metrics_persistence.py before` | 写入 Grafana 临时状态并记录历史成本 |
| `docker compose -p tripilot-metrics-ca74 --profile observability restart prometheus grafana` | 重启成功 |
| `.venv/bin/python /private/tmp/tripilot_metrics_persistence.py after` | 历史成本与 Grafana 状态保留；临时文件夹删除 |

根目录运行 `PATH=/path/to/node/bin:$PATH npm exec --offline -- openspec validate metrics-cost-dashboard-v1`：通过。

对所有修改的 Python 文件运行 Ruff，仍有 17 条既有问题；用 `git show HEAD:<file>` 的内容逐文件执行相同 Ruff 检查，错误规则与数量完全一致。未借本 change 清理无关 lint。新文件检查通过。

冒烟脚本是本地临时验收工具。真实 OTLP 样本：API 与 Worker 各 2 次已返回 LLM 调用，各累计 $0.00009；Worker 规划 start=2、success=1、failure=1；API 状态码 200=2、500=1、404=1。Grafana API 确认最后版本已 provision 16 个面板。持久化检查使用 Prometheus 历史查询，避免把进程消失后的无当前样本误认为数据丢失。

单元测试覆盖 trace 采样率 0 / 0.1、独立 metrics 初始化及关闭 flush、导出异常、规划成功/失败/取消/保存失败/跳过/过期、调用取消与失败后再次返回、响应返回后规划失败、缺用量、未知价格、非法估算、显式免费、MCP 空结果/验证失败/超时/传输失败/限流重试，及无界 HTTP 属性过滤。复查发现的取消遗漏、付费零估算和规划终态延迟问题均先见测试失败再修复；复查通过。

## 离线价格核验

使用 LiteLLM 1.97.0 自带价格表（`LITELLM_LOCAL_MODEL_COST_MAP=True`）查询 `get_model_info`，并用假 `ModelResponse` 验证 `completion_cost`：

| 模型 | 输入 USD/Token | 输出 USD/Token | 120 输入 + 45 输出估算 |
| --- | --- | --- | --- |
| `gpt-4o-mini` / `openai/gpt-4o-mini` | 0.00000015 | 0.0000006 | $0.000045 |
| `dashscope/qwen-plus` | 0.0000004 | 0.0000012 | $0.000102 |
| `qwen-plus` / `openai/qwen-plus` | 未识别 | 未识别 | 计未知，不能视为免费 |

本工作树没有实际部署 `.env`，因此只能确认示例模型及上述别名。实际供应商端点使用 OpenAI 兼容协议时，模型前缀可能无法匹配价目；须按 README 用部署配置核验。未知计数会反映此情况。

## 成本口径与限制

- 是 LLM 估算成本，不等于供应商账单；不包含 MCP、基础设施、税费、优惠、套餐或用户扣费。
- 未返回响应的超时/取消/供应商内部重试可能已产生费用，但没有可信 usage，无法估算。已返回响应按 LiteLLM 价目和 usage 估算；缓存、推理 Token、供应商特殊计价是否准确取决于其响应与 LiteLLM 支持。
- `increase` 需要至少两个样本；首次导出前累计量成为基线，区间量可能低估且以后不会自动补回。当前进程累计成本面板显示已记录金额，重启重置、退出进程不再显示，不能代替历史账本。
- 异常退出或接收端不可用可能损失尚未导出的数据。Prometheus/Grafana 数据持久化；Jaeger 仍使用现有内存存储。

验证结束后关闭独立 Compose 项目（不删除命名卷），释放本机端口。用户开发环境可通过 `make dev-observability` 启动。

## Review 后续与归档

- 同步上下文管理器改用 `Generator[T]` 返回注解，消除 Basedpyright 的弃用提示；49 项相关测试通过。
- 根目录 `pyrightconfig.json` 与后端配置显式指定 Python 3.14；从两个目录运行 Basedpyright 均为 0 错误、0 警告，不再依赖命令行版本覆盖。
- `openspec archive metrics-cost-dashboard-v1 --yes` 成功，将四项新增需求同步到 `openspec/specs/internal-metrics-dashboard/spec.md`，并归档到本目录。
