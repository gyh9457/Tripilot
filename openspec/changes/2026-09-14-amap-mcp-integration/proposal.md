# 2026-09-14-amap-mcp-integration

> 把高德官方 MCP 接进 LangGraph 生成链路，让 planner 在生成行程时能调用真实工具（POI 搜索 / 天气 / 路线），替代当前「纯模型知识生成坐标」的不可靠做法。当前 `backend/src/infrastructure/llm/` 仅用 LiteLLM `acompletion` 一次性出 JSON（`graph.py` 的 `generate` 节点跑 `planner.py` 的 `plan_itinerary`），无任何外部工具能力。本变更补齐工具调用闭环，并定义降级契约，使高德不可用时仍能正常生成。

## 概述

新增「生成时工具调用（agent-tool-use）」能力，覆盖：

1. **MCP 桥接层**：后端在生成时连接高德官方托管 MCP 服务（Streamable HTTP），拉取并缓存工具 schema（排除 `maps_schema_*` 深链类，其余规划类工具全接；具体以 `list_tools()` 实际返回为准，当前约 12 个）。
2. **工具调用循环**：`generate` 节点改为带 `tools` 调 `acompletion`；若模型返回 `tool_calls`，在当期 session 内 `call_tool` 执行并把结果以 `tool` role 消息回填，再调模型，直到无 `tool_calls` 或达步数上限，最终产出 `TripPlan` JSON。
3. **降级兜底**：高德连接 / 鉴权 / 配额失败 → 跳过工具、走纯模型生成（与现有行为一致）；单次 `call_tool` 超时（30s）→ 丢弃该结果、模型用自身知识兜底；连续多轮工具无有效结果 → 提前结束工具循环、由模型直接收尾；均不阻断生成。

不引入本地 MCP 进程、不引入 LangChain agent、不处理坐标系统一（见 O4）、不动前端（地图 UI 属方向 2，独立变更）。

## Why

- 当前 planner 仅靠模型自有知识生成景点坐标与行程，坐标经常失真、且无法验证 POI 真实存在——这是方向 4「Agent 式规划」只完成「对话外壳」、未补「工具能力」的残留短板。
- 高德官方已提供托管 MCP 服务（含国内 POI / 天气 / 交通等工具，当前约 12 个规划类工具可用），后端零本地进程即可接入，是补齐工具能力成本最低的路径。
- 现有架构已为扩展留好口子：`graph.py` 的 `generate` 节点是独立环节；LiteLLM `acompletion` 原生支持 `tools`/`tool_calls`，只需在封装层透传。

## 决策点

### D1. 接入 transport（已定：Streamable HTTP）

- 高德官方托管 **Streamable HTTP（官方首推）**：`https://mcp.amap.com/mcp?key=YOUR_KEY`。官方「快速接入」文档明确"推荐用户使用 Streamable HTTP"。
- **不保留 SSE 备选**。SSE（`https://mcp.amap.com/sse?key=YOUR_KEY`）是高德早期旧端点，已非首推。按 YAGNI 不在后端做 transport 可配置切换，固定使用 Streamable HTTP——其无状态/可恢复会话模型更适合服务间调用。与本项目现有 SSE 推送栈**不是同一回事**（MCP 是后端→高德的服务间调用，前端生成进度推送是另一路），二者无关。

### D2. MCP 客户端库（已定：标准 `mcp` PyPI SDK）

- 选 **标准 `mcp` PyPI 包（非高德出品）的 Streamable HTTP client**（`streamable_http_client`）。理由：`langchain-mcp-adapters` 的 `MultiServerMCPClient.get_tools()` 每次工具调用都新建 ClientSession（官方明注），对高频生成后端是浪费；`mcp` 标准包可在单次生成内复用同一 session、跨「模型↔工具」多轮往返，更贴合 FastAPI+asyncio 的 session 生命周期控制，且能直接喂 LiteLLM `acompletion(tools=...)` 做 tool-call loop，不必引 LangChain agent。（实测安装版本 2.2.0，函数为 `streamable_http_client`，带下划线。）
- **高德没有任何 Python SDK / 需 pip 安装的包**：后端只需 `pip install mcp`（+ 可选 `langchain-mcp-adapters` 仅用于 schema 转换），不安装任何高德出品包。

### D3. 工具调用循环的边界（已定：O2）

- 工具调用循环**发生在单次 `generate` 尝试内部**，不消耗外层 `validate` 的 2 次校验重试预算（与 `trip-generation` 主 spec「校验失败后带错误原因自我修正」正交，互不叠加调用轮次）。

### D4. 降级契约（已定）

- **连接 / 鉴权 / 配额失败**：生成入口 `try` 包住 MCP 连接，失败则跳过工具、走纯模型生成（与现有行为一致）。
- **单次 `call_tool` 挂起 / 超时**：建连与调用分开计时——建连（含 `initialize`）受 `_CONNECT_TIMEOUT_SECONDS`=10s 约束，单次调用因连接已复用、只覆盖执行本身，受 `_CALL_TIMEOUT_SECONDS`=30s 约束（含网络挂起场景）；超时或抛错 → 丢弃该工具结果，模型用自身知识兜底，不阻断生成（不挂起生成）。
- 降级事件记录日志（可观测性后续补），便于排障。

### D5. 工具集（已定：排除深链类，其余规划类全接）

- 接入高德官方提供的、用于行程规划的、且非深链类的全部工具；具体以 `list_tools()` 实际返回为准，当前规划类工具约 12 个（含 POI 文本 / 周边 / 详情搜索、地理编码、逆地理编码、IP 定位、天气、驾车 / 公交 / 步行 / 骑行路线、距离测量）。
- 排除 `maps_schema_*` 深链工具（唤起高德 App / 打车 / 生成专属地图 URI，约 3 个），留给方向 2 前端生成「分享 / 导航」链接，不在本变更。

### D6. 凭据与鉴权（已定）

- Key 类型必须「Web 服务」平台（误用 JS API key 会鉴权失败）；存环境变量 `AMAP_MCP_KEY`，配置进 `.env`，**不硬编码**。
- Key 直接拼 URL query `?key=`，不进 header。

### D7. 坐标系统一（已从 proposal 删除，O4 已移除）

- 高德返回 GCJ-02 是事实，但当前无地图消费方，**本变更不建立坐标系约束**；等方向 2（地图可视化）落地再立约。

### D8. 高德日配额缓存（已定：先不做，列入待办）

- 高德 Web 服务有日调用配额，工具调用会计入。决定：**本变更先直连、不做缓存层**，保持最小改动；若后续观测到配额吃紧，再评估对常见查询结果（如 geo 编码、固定 POI 搜索）加本地缓存 / 限流。已列入待办（见 `mine/待办任务.md`）。

### D9. `client.py` 是否已透传 `tools`/`tool_calls`（已确认：否，需补一层）

- 已直接读码确认：现有 `llm_complete(system_prompt, user_prompt, *, model)` 仅做一次纯文本 `acompletion`（无 `tools`/`tool_calls`/`tool_choice` 入参，返回纯字符串）；`graph.py`、`requirement_parser.py` 均单发调用。全 llm 目录 grep 无 `tools`/`tool_calls`/`tool_choice` 透传。
- 结论：实现时需在 `client.py` 补一层 tool-call 支持——新增可接收 `tools`/`tool_choice`、并返回含 `tool_calls` 的完整消息（而非仅 content）的函数；`graph.generate` 负责「模型↔工具」多轮回填循环。LiteLLM 原生支持 `tools`，封装层补齐即可，非阻塞。

## What Changes

### 后端（`backend/src`）

- `infrastructure/llm/mcp_bridge.py`（**新增**）：MCP 桥接层。封装 Streamable HTTP client 连接、**一次生成内复用同一会话**（不再每次调用重建连接）、拉取并缓存规划类工具 schema（`list_tools`，排除 `maps_schema_*` 深链类，具体以实际返回为准）、在会话内执行 `call_tool`（调用受 30s 超时、建连受 10s 超时）。
- `infrastructure/llm/client.py`：透传 `tools` / `tool_calls`（D9 核实后补全），支持 tool-call loop 所需的「模型↔工具」多轮回填。
- `infrastructure/llm/graph.py`：`generate` 节点改为「带 tools 调 `acompletion` → 回填 tool 结果 → 再调」的循环，直到无 `tool_calls` 或达步数上限；循环在单次 generate 尝试内部（D3）。
- `infrastructure/llm/planner.py`（`plan_itinerary`）：接收桥接层传入的工具 schema 与执行回调；最终仍产出 `TripPlan` JSON，契约不变。
- `infrastructure/config.py`：`Settings` 加 `amap_mcp_key: str | None = None`（不再需要 `amap_mcp_transport` 配置，固定 Streamable HTTP）。
- `domain/interfaces/mcp.py`（**新增**，可选）：`McpToolProvider` Protocol，便于单测用 Fake 实现。
- 依赖：`pyproject` / `requirements` 加 `mcp`（+ 可选 `langchain-mcp-adapters`）。

### 测试与配置

- 后端单测：`mcp_bridge` 用 Fake session 验证「拉取规划类工具（排除 `maps_schema_*` 深链类）」「call_tool 超时 / 抛错丢弃」「一次会话内多次调用只建连一次」「连接失败降级纯模型」；`graph.generate` 用 stub 工具验证「模型返回 tool_calls → 执行 → 回填 → 再调 → 终态产出 TripPlan」、不触发额外 validate 重试，以及「连续空结果熔断、纯模型收尾」。
- 配置：`.env.example` 补 `AMAP_MCP_KEY`（仅需此一项，transport 固定 Streamable HTTP）。
- **无 Alembic 迁移**（纯 infra 变更，无 schema 改动）；**无前端改动**（地图 UI 属方向 2）。

## 影响面（Impact）

- **新增 capability**：`openspec/specs/agent-tool-use/spec.md`（ADDED），含 Requirement「生成时工具调用」+ 降级场景 + 工具集边界。
- **修改 trip-generation 生成链路**：`graph.generate` / `client` / `planner` 支持工具调用；与「校验失败后带错误原因自我修正」的 2 次重试预算正交（D3）。
- **后端文件 ~6 个（1 新增桥接层 + 4 改 + 1 依赖清单）**；无 DB 迁移、无前端文件。
- **默认无副作用**：未配置 `AMAP_MCP_KEY` 时，桥接层跳过、行为与现有纯模型生成完全一致。

## Out of Scope（明确不做）

- 本地起 MCP 进程（stdio 方式）。
- 引入 LangChain agent / `MultiServerMCPClient`。
- 坐标系统一 / GCJ-02 转换（O4 已移除，方向 2 再立约）。
- 前端地图与「分享 / 导航」深链（方向 2 独立变更，仅预留 3 个 `maps_schema_*` 工具不在本变更）。
- 工具结果持久化 / 复用缓存层（D8 已定：本变更先直连、不做缓存，后续按需再加）。
- 高德配额告警 / 可观测面板（降级日志先打，dashboard 后续）。

## 约定（落地时遵循）

- 鉴权：Key 拼 URL query，类型必须 Web 服务 key，存 `AMAP_MCP_KEY`，不硬编码。
- 并发：一次生成内复用同一 MCP session（不跨生成共享连接，避免串消息）。
- 降级：连接 / 鉴权 / 配额失败 → 纯模型；单次工具调用超时（30s）→ 丢弃兜底；连续多轮工具无有效结果 → 停止工具循环、纯模型收尾；均不阻断生成。
- 工具集：排除 `maps_schema_*` 深链类，其余规划类工具全接；具体以 `list_tools()` 实际返回为准（当前约 12 个）。

## 验证

- 后端：`pytest` 覆盖桥接层（拉取规划类工具 / call_tool 超时 / 连接失败降级）与 `graph.generate` 的 tool-call loop（多轮回填 → 终态 TripPlan、不触发额外 validate 重试）。
- 手动冒烟：配置 `AMAP_MCP_KEY` 后生成一段国内行程 → 行程中出现经高德验证的真实坐标 / POI；去掉 Key → 生成行为回退到纯模型、不报错。
- 类型检查：`basedpyright backend/src` 通过。
