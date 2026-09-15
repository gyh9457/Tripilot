# Tasks: amap-mcp-integration

实现「高德 MCP 接入」为生成链路补齐真实地图工具调用与降级能力。改动集中在后端 `infrastructure/llm`（桥接层 + client 透传 + 生成图工具循环）与 `config`，无 Alembic 迁移、无前端改动。按 proposal / specs / design 落地；`openspec validate` 与 `archive` 属收尾流程，不在本清单内。

## 1. 依赖与配置（D1）

- [x] 1.1 `backend/pyproject.toml`：加 `mcp`（标准 MCP Python SDK），用 `uv add mcp` 安装；`langchain-mcp-adapters` 不进必需依赖。
- [x] 1.2 `backend/src/infrastructure/config.py`：`Settings` 加 `amap_mcp_key: str | None = None`（仅此一项，transport 固定为 Streamable HTTP）。
- [x] 1.3 `backend/.env.example`：补 `AMAP_MCP_KEY`（仅此一项）。
- [x] 1.4 引入后跑 `basedpyright backend/src` 确认类型与 Python 3.9+ 兼容（design §6 Risks 已列 SDK 版本风险）。

## 2. client.py 补 tool-call 透传层（D9）

- [x] 2.1 `backend/src/infrastructure/llm/client.py`：抽共享 helper `_resolve_model(model)`，逻辑为「`resolved = model or settings.llm_model`；若 `resolved` 无 `/` 前缀则补 `openai/`」，被 `llm_complete` 与新增 `llm_chat` 共用，避免重复。
- [x] 2.2 同文件新增 `async def llm_chat(messages: list[dict], *, tools: list[dict] | None = None, model: str | None = None) -> ModelResponse`：封装 `acompletion(model=_resolve_model(model), api_base=settings.llm_base_url or None, api_key=settings.llm_api_key or None, messages=messages, tools=tools, tool_choice="auto" if tools else None, temperature=0.7, stream=False, drop_params=True)`，返回完整 `ModelResponse`（含 `choices[0].message.tool_calls`）。
- [x] 2.3 `llm_complete` 签名与行为保持不变（保护 `requirement_parser.py` 等既有调用方）；工具循环改用 `llm_chat`。

## 3. MCP 桥接层（D1 / D2 / D4）

- [x] 3.1 `backend/src/domain/interfaces/mcp.py`（新增）：定义 `McpToolProvider` Protocol（`list_tools()` / `call_tool(name, args)`），便于单测用 Fake 实现注入（design §5 / §7）。
- [x] 3.2 `backend/src/infrastructure/llm/mcp_bridge.py`（新增）：实现 `McpToolProvider`。
  - 3.2.1 `open_session()` + `McpSession.list_tools()`：用标准 `mcp` SDK `streamable_http_client` 连 `https://mcp.amap.com/mcp?key={AMAP_MCP_KEY}` 并 `initialize()`，**一次生成只建一条连接**，该次生成内所有工具调用与首次 schema 拉取复用同一会话；工具列表过滤 `maps_schema_*` 深链类，schema 进程内惰性缓存（命中缓存时连 `list_tools` 往返也省掉）。建连受 `_CONNECT_TIMEOUT_SECONDS`(10s) 约束（design D1 / D4）。
  - 3.2.2 `McpSession.call_tool(name, args)`：在**已建立的连接**上执行，仅调用本身受 `_CALL_TIMEOUT_SECONDS`(30s) 约束（旧实现把建连与调用压在同一份 15s 预算内，是超时频发主因）；超时（含网络挂起）或抛错 → 返回空串（模型兜底），不阻断（design D4）。
  - 3.2.3 结果过大时先截断（保留前 N 字符 / 结构化摘要，N 默认约 4000）再返回（design D4「工具结果过大」）。
  - 3.2.4 未配置 key / 连接失败 / 鉴权失败 / 配额耗尽 → 桥接层标记不可用、不抛异常；降级事件记日志含原因（design D4）。
  - 3.2.5 工具返回**空结果或错误结果**（不抛异常，如模型用编造 POI ID 查详情返回空壳 JSON）→ 显式记日志「返回空结果 / 返回错误结果」，供工具循环统计连续失败（design D4）。

## 4. graph.py 工具调用循环（D3 / D4）

- [x] 4.1 `backend/src/infrastructure/llm/graph.py`：`_generate` 改造——入口 `async with amap_bridge.open_session() as mcp:`（会话为 `None` 或拿不到 schema 则降级纯模型），否则在该会话上驱动「模型↔工具」循环。
  - 4.1.1 `messages = [system, user(+错误反馈)]`；`resp = await client.llm_chat(messages, tools=tool_schemas)`。
  - 4.1.2 `resp.choices[0].message.tool_calls` 为空 → 取 `content` 跳出；否则对每个 `tool_call`：`result = await mcp.call_tool(name, args)`（30s 超时），append `{"role":"tool","tool_call_id":tc.id,"content":result}`，回到 4.1.1。
  - 4.1.3 循环受 `MAX_TOOL_STEPS = 8` 约束；达上限仍有 `tool_calls` 时以当前 `content` 作最终结果，不判失败。
  - 4.1.4 `_generate` 仍只 `return {"plan":..., "errors":..., "attempts": state["attempts"] + 1}`——**一次生成对外仍记一次 `attempts`，不消耗 `trip-generation` 的 2 次校验重试预算**；`MAX_ATTEMPTS` / `_route` 不动（design D3）。
  - 4.1.5 熔断：本轮所有工具结果均为空则连续失败 +1，中途拿到有效结果则清零；连续 `MAX_CONSECUTIVE_TOOL_FAILURES = 2` 轮 → 追加「工具不可用，请直接输出完整 JSON」的用户消息，并**不带 `tools`** 再请求一次模型收尾（模型无法再调工具）。避免模型拿空串反复换姿势重试、把步数跑满。
- [x] 4.2 未配置 key / 桥接层不可用时：`_generate` 入口 `try` 包住会话建立与 schema 获取，失败则降级走 `llm_complete` 纯模型（design D4，与 spec R3 / R6 一致）。

## 5. 测试与校验（design §7）

- [x] 5.1 `mcp_bridge` 单测（Fake session）：`list_tools` 正确过滤 `maps_schema_*`；`call_tool` 超时丢弃、`call_tool` 抛错（鉴权失败）降级为空串；**一次会话内多次 `call_tool` 只建连一次**；建连失败 / 未配置 key → `open_session` yield None。
- [x] 5.2 `graph` 工具循环单测（stub 工具）：构造返回 `tool_calls` 的假模型 → 验证「执行 → 回填 → 再调 → 终态产出 `TripPlan`」；达 `MAX_TOOL_STEPS` 上限时以当前 content 产出、不抛错；**连续空结果触发熔断**（最后一次请求不带 `tools`、工具调用次数 = 阈值）；中途拿到有效结果时计数清零、不误熔断；**`attempts` 只 +1、不触发额外 `validate` 重试**。
- [x] 5.3 降级路径单测：未配置 key → 纯模型、`llm_chat` 不被调用；会话不可用 / 拿不到工具 schema → 降级纯模型、无异常。
- [x] 5.4 类型检查 `basedpyright backend/src` 通过；既有后端测试除两条基线陈旧断言外全绿（确认未破坏 `requirement_parser.py` 等调用方）。
- [ ] 5.5 本地手动冒烟：配置 `AMAP_MCP_KEY` 生成国内行程 → 出现经高德验证的真实坐标 / POI；去掉 key / 断网 → 纯模型兜底、无 5xx、无生成失败消息。
