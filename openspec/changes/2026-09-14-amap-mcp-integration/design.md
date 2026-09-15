# 设计说明：高德 MCP 接入（agent-tool-use）

本 change 为行程生成链路补齐真实地图工具调用能力：后端在生成时连接高德官方托管 MCP 服务，让模型在生成行程时可检索 POI / 坐标 / 路线 / 天气等真实数据，并定义「高德不可用→降级纯模型」的契约。设计覆盖桥接层、client 透传层、生成图内的工具调用循环与降级策略。

## 1. Context（基于真实代码，非臆测）

- `infrastructure/llm/client.py`：`llm_complete(system_prompt, user_prompt, *, model)` 只做一次纯文本 `acompletion`（无 `tools`/`tool_calls`/`tool_choice` 入参，返回字符串）。**全 llm 目录无 tool 透传**——这是 D9 已确认的阻塞点。
- `infrastructure/llm/graph.py`：`_generate(state)` 是真正调用 `client.llm_complete` 的节点（`graph.py:65`）；`plan_itinerary(trip)`（`graph.py:116`）跑 `START → generate → validate` 图，`MAX_ATTEMPTS = 2`（`graph.py:24`）即 `trip-generation` 的校验重试预算。`_route`（`graph.py:95`）按 `attempts < MAX_ATTEMPTS` 决定是否重跑 `generate`。
- `infrastructure/llm/planner.py`：**仅为领域适配器**——`LiteLLMItineraryPlanner.generate` 调用 `plan_itinerary` 把 `TripPlan` 转成 `Trip` 实体（`planner.py:53`），**不参与 LLM 调用、不含 `plan_itinerary`**。
- `infrastructure/config.py`：`Settings` 仅有 `llm_*` / `redis_url` / `frontend_url`，无 amap 字段。

> **与 proposal 的偏差澄清**：proposal「What Changes」把工具调用循环写在 `planner.py` 的 `plan_itinerary`。实际 `plan_itinerary` 在 `graph.py`，`planner.py` 只是后处理适配器。本 design 将工具循环落在 `graph.py` 的 `_generate` 节点（唯一调用 client 处），`planner.py` 保持不变。这属于设计落地时对 proposal 实现位置的自然校正，能力契约不变。

## 2. Goals

- 已配置凭据时，生成过程可调真实地图工具，坐标/POI 以工具结果为准。
- 工具调用在单次 `generate` 尝试内部闭环，不消耗 `trip-generation` 的 2 次校验重试预算。
- 高德连接/鉴权/配额失败或单次工具超时时，降级为纯模型生成，不报错、不阻断。
- 未配置凭据时，行为与无此能力完全一致（桥接层根本不初始化）。

## 3. Non-Goals（明确不做）

- 本地起 MCP 进程（stdio）、引入 LangChain agent / `MultiServerMCPClient`。
- 坐标系统一 / GCJ-02 转换（O4 已移除，方向 2 地图落地再立约）。
- 前端地图与「分享/导航」深链（方向 2 独立变更，`maps_schema_*` 工具不接入）。
- 工具结果持久化 / 配额缓存层（D8 已定：先直连，后续按需再加）。
- 配额告警 / 可观测面板（降级日志先打，dashboard 后续）。

## 4. Decisions

### D1. 接入 transport 与会话生命周期

- 固定 **Streamable HTTP**：`https://mcp.amap.com/mcp?key={AMAP_MCP_KEY}`（官方首推，支持会话恢复，适合服务间调用）。不保留 SSE 备选（YAGNI）。
- 标准 `mcp` PyPI 包（`streamable_http_client`，实测版本 2.2.0），非高德出品。
- **per-generation 会话复用**：一次生成开一条连接（`async with streamable_http_client(url)` + `ClientSession` + `initialize()`），**该次生成内的所有工具调用与首次 schema 拉取都复用同一条 session**，生成结束关闭。Streamable HTTP 的 `ClientSession` 依赖会话 ID 与消息序号维持状态，并发生成共用同一条 session 会互相串消息，故只在单次生成内复用、不跨生成共享。
  - 理由（实测修正）：最初实现为「每次 `call_tool` 都新建连接并重新 `initialize()`」，单次生成最多产生 9 次建连；实测连接建立 + initialize 约数秒，既拖慢生成，也让「建连开销 + 调用」挤在同一份超时预算里频繁触发超时。改为 per-generation 复用后降至 1 次。
- 工具 schema 列表（`list_tools`）进程内惰性缓存，命中缓存时连 `list_tools` 往返都省掉；首次未命中时由当前会话拉取，与工具调用共用连接。

### D2. 工具 schema 转换

- 高德 `session.list_tools()` 返回 MCP 工具（`name`/`description`/`inputSchema`）；LiteLLM `tools` 格式为 `{"type":"function","function":{"name","description","parameters":<json schema>}}`。
- **优先手写字段映射**（最小依赖，不引 LangChain）：`tools = [{"type":"function","function":{"name":t.name,"description":t.description,"parameters":t.inputSchema}} for t in mcp_tools if not t.name.startswith("maps_schema_")]`。
- `langchain-mcp-adapters` 仅作为**可选**备选（若手写映射遇到字段差异再考虑），不作为必需依赖。

### D9. client.py 补 tool-call 透传层（最小改动）

不修改 `llm_complete` 签名（避免破坏 `graph._generate` 之外的既有调用方，如 `requirement_parser.py`），**新增**一个底层函数：

- `async def llm_chat(messages: list[dict], *, tools: list[dict] | None = None, model: str | None = None) -> ModelResponse`：封装 `acompletion(model=_resolve_model(model), api_base=settings.llm_base_url or None, api_key=settings.llm_api_key or None, messages=messages, tools=tools, tool_choice="auto" if tools else None, temperature=0.7, stream=False, drop_params=True)`，返回完整 `ModelResponse`（含 `choices[0].message.tool_calls`）。
- 模型解析/路由逻辑抽到共享 helper `_resolve_model(model)`：`resolved = model or settings.llm_model`；若 `resolved` 且不含 `/` 前缀则补 `openai/`，`llm_chat` 与 `llm_complete` 都调用它，避免重复实现。
- `llm_complete` 保留原样（纯文本单发），工具循环改用 `llm_chat`。

### D3 + 工具循环：落在 `graph._generate` 内部

- `_generate` 改造为：`async with amap_bridge.open_session() as mcp:` 建立本次生成的会话；会话为 `None` 或拿不到工具 schema 时走 `llm_complete` 纯模型。否则在节点内部驱动「模型↔工具」循环：
  1. `messages = [system, user(+错误反馈)]`；`resp = await client.llm_chat(messages, tools=tool_schemas)`。
  2. 若 `resp.choices[0].message.tool_calls` 为空 → 取 `content` 跳出循环。
  3. 否则对每个 `tool_call`：`result = await mcp.call_tool(name, args)`（会话内调用，30s 超时，见 D4）；将 `{"role":"tool","tool_call_id":tc.id,"content":result}` append 到 `messages`。
  4. 若本轮所有工具结果均为空（失败／空结果）计入连续失败；连续 `MAX_CONSECUTIVE_TOOL_FAILURES = 2` 轮则**熔断**：追加一条「工具不可用，请直接输出完整 JSON」的用户消息，并**不带 `tools`** 再请求一次模型收尾（模型无法再调工具）。中途任一工具返回有效结果则清零计数。
  5. 循环受 `MAX_TOOL_STEPS = 8` 步数上限约束；达上限仍有 `tool_calls` 时，以当前 `content` 作为最终结果（不判失败）。
- **关键**：整个循环发生在单次 `_generate` 调用内，`_generate` 仍只 `return {"plan":..., "errors":..., "attempts": state["attempts"] + 1}`——即**一次生成对外仍记为一次 `attempts`**，不消耗 `trip-generation` 的 2 次校验重试预算（与 spec R2「工具调用在单次生成内闭环」一致）。`MAX_ATTEMPTS=2` 的 `_route` 逻辑完全不动。

### D4. 降级与超时契约

- **未配置 key**：桥接层不初始化，`_generate` 不传 `tools`，走 `llm_complete` 纯模型（与 spec R6 一致）。
- **连接 / 鉴权 / 配额失败**：`_generate` 入口 `try` 包住会话建立与 schema 获取，失败则降级纯模型；异常不外抛、不阻断。
- **建连与调用超时分开计**：建连（含 `initialize`）受 `_CONNECT_TIMEOUT_SECONDS`（10s）约束；单次工具调用因连接已复用，只覆盖执行本身，受 `_CALL_TIMEOUT_SECONDS`（30s）约束。超时（含网络挂起）或抛错 → 丢弃结果（返回空串），模型以自身知识兜底，不阻断生成（与 spec R4 一致）。
  - 旧实现把建连与调用压在同一份 15s 预算内，是超时频发的主因；拆分后调用预算更从容。
- **工具返回空 / 错误结果**：这类情况**不抛异常**（例如模型用编造的 POI ID 查详情，高德返回空壳 JSON），最容易变成「模型拿空串反复换姿势重试、把步数跑满」。桥接层必须显式记日志（`返回空结果` / `返回错误结果`），并由工具循环按 D3 步骤 4 熔断。
- **工具结果过大**：`call_tool` 返回先截断（保留前 N 字符或结构化摘要，N 由实现定，默认约 4000）再回填，避免异常长返回撑爆 prompt。
- 所有降级事件记日志（含原因），便于排障；dashboard 后续补。

### 工具集边界

- 以 `session.list_tools()` 实际返回为准，过滤掉 `maps_schema_*` 深链类（唤起高德 App / 打车 / 生成专属地图 URI），其余规划类工具全接（当前约 12 个，含 POI 搜索 / 周边 / 详情 / 地理编码 / 逆地理编码 / IP 定位 / 天气 / 驾车·公交·步行·骑行路线 / 距离测量）。与 spec R5 一致。

### config 与依赖

- `infrastructure/config.py`：`Settings` 加 `amap_mcp_key: str | None = None`（仅此一项，transport 固定）。
- `.env.example`：补 `AMAP_MCP_KEY`（仅此一项）。
- `pyproject` / `requirements`：加 `mcp`（标准 MCP Python SDK）。`langchain-mcp-adapters` 仅可选，不在必需依赖内。

## 5. 文件改动清单

| 文件 | 动作 | 说明 |
|------|------|------|
| `infrastructure/llm/mcp_bridge.py` | 新增 | MCP 桥接层：`open_session()`（per-generation 复用会话，建连 10s 超时，失败 yield None）、`McpSession.list_tools`（过滤 `maps_schema_*`、schema 进程内缓存）、`McpSession.call_tool`（30s 超时降级、空/错误结果记日志）、未配置/失败降级标志 |
| `infrastructure/llm/client.py` | 改 | 新增 `llm_chat(messages, *, tools, model)` 透传 `tools`/`tool_calls`，返回完整 `ModelResponse`；`llm_complete` 不变 |
| `infrastructure/llm/graph.py` | 改 | `_generate` 内加工具调用循环（`MAX_TOOL_STEPS=8`），降级走纯模型；不触碰 `attempts` 预算与 `_route` |
| `infrastructure/config.py` | 改 | 加 `amap_mcp_key` |
| `domain/interfaces/mcp.py` | 新增（可选） | `McpToolProvider` Protocol，便于单测用 Fake 实现 |
| `pyproject` / `requirements` | 改 | 加 `mcp` 依赖 |

**无 Alembic 迁移**（纯 infra 变更，无 schema 改动）；**无前端改动**。

## 6. Risks

- **模型不调用工具**：退化为纯模型生成（符合预期，非缺陷）；若发现关键坐标失真，后续在 prompt 中强制要求调用地理编码工具。
- **工具结果过大**：已纳入 D4「工具结果过大」截断策略（`call_tool` 返回先截断再回填），N 值实现时定。
- **高频连接开销**：已由 per-generation 会话复用缓解（单次生成 9 次建连 → 1 次）。剩余的连接建立成本与连接池 / schema 预热留待 D8 缓存层一并评估，本变更不预做。
- **`mcp` SDK 版本**：需确认与后端 Python 版本兼容（后端 venv 为 Python 3.9+）；引入后跑 `basedpyright` 确认类型。
- **坐标系统一**：本变更不做，高德返回 GCJ-02；前端地图消费时（方向 2）再立约，当前纯文本行程不受影响。
- **配额**：先直连，超额即降级纯模型（不报错），不阻断业务；观测后按需加缓存/限流。

## 7. 测试策略

- `mcp_bridge` 单测（Fake session）：`list_tools` 正确过滤 `maps_schema_*`；`call_tool` 超时（>30s）丢弃；`call_tool` 返回空 / 错误结果记日志且不抛异常；**一次会话内多次 `call_tool` 只建连一次**；建连失败 / 未配置 key → `open_session` yield None（调用方降级纯模型）。
- 单测用 `McpToolProvider` 的 Fake 实现注入桥接层，隔离真实 MCP 连接（见文件清单 `domain/interfaces/mcp.py`）。
- `graph` 工具循环（stub 工具）：构造返回 `tool_calls` 的假模型 → 验证「执行 → 回填 → 再调 → 终态产出 `TripPlan`」；验证达 `MAX_TOOL_STEPS` 上限时以当前 content 产出、不抛错；验证**连续空结果触发熔断**（最后一次请求不带 `tools`、工具调用次数 = 阈值）；验证中途拿到有效结果时计数清零、不误熔断；验证 **`attempts` 只 +1、不触发额外 `validate` 重试**。
- 降级路径：未配置 `amap_mcp_key` → `open_session` yield None → 纯模型、`llm_chat` 不被调用；会话建立失败或拿不到工具 schema（鉴权失败等）→ 降级纯模型、无异常；工具循环整体抛错 → 降级纯模型、无异常。
- 类型检查：`basedpyright backend/src` 通过。

## 8. 验收对齐

- 配置 `AMAP_MCP_KEY` 后生成一段国内行程 → 行程中出现经高德验证的真实坐标 / POI（模型实际调用了 POI/geo 工具）。
- 去掉 `AMAP_MCP_KEY` → 生成行为回退纯模型、不报错、输出结构不变。
- 高德服务不可达（断网 / 错误 key / 配额耗尽）→ 生成仍成功（纯模型兜底），无 5xx、无生成失败消息。
- `basedpyright` 与既有后端测试全绿；无 DB 迁移、无前端改动。
