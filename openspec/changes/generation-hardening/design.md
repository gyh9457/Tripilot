# generation-hardening — Design

> 本变更只收尾生成链路与进度展示的质量/性能债，不涉及新 capability、无 DB 迁移。跨进程的「高德多 worker 并发限流根治」明确不在本变更范围（见 proposal 影响面），其并发策略由后续部署变更定。

## 约束与基线

- 实测基线（09-15 16:30，早于当日 17:00 的「单会话复用 + 连续失败熔断」修复）：单次生成 ~277s / 18 次 LLM 调用，已逼近 arq 默认 `job_timeout=300s`。
- 真实耗时大头是**校验失败重入 `_generate`、再跑一整轮工具循环**（graph.py:234 `_route` 回边），而非空跑 8 步——空转已被 `MAX_CONSECUTIVE_TOOL_FAILURES=2` 熔断兜底。
- 可验证目标：单次生成 < 120s（步数→3 的 09-15 估算为 60–90s）。

---

## D1. 工具循环步数上限 8→3（`agent-tool-use`）

- 位置：`backend/src/infrastructure/llm/graph.py` 中 `MAX_TOOL_STEPS`（当前 8）。
- 落地：改为 **3**，或提升为环境变量（如 `GENERATION_MAX_TOOL_STEPS`，默认 3）以便部署期按 worker 并发微调。
- 语义：杠杆只作用于「成功多步工具调用」场景（POI 搜索→详情→路线回填）；空转步已由熔断器 `MAX_CONSECUTIVE_TOOL_FAILURES=2` 兜底，本项不重复处理空转。
- 风险与回归：步数收紧可能减少 POI 回填轮次、略降准确度。守门见 tasks 收尾项的「回归守门」。若观测到 POI 质量下降，回调至 4–5。

---

## D2. 校验重试不再重跑工具循环（`trip-generation` + `agent-tool-use`）

- 现状：`_route` 在业务校验失败（graph.py:234）回边到 `generate`，重跑**整轮**工具循环——约占一半耗时。关键事实：`_generate`（graph.py:171-179）**每次都从 `[system, user]` 重建 messages**，`PlanState` 也不携带消息历史，故上一轮的工具结果在重试时已被丢弃。
- 目标：校验重试应基于**上一次已采集的上下文（含工具结果）**直接请求模型修正，不再调用任何工具。
- 落地（必须改造 state，否则工具上下文会丢失）：
  1. 在 `PlanState` 增加 `messages: list[dict] | None` 字段，默认 `None`。
  2. 首轮 `_generate`：构建 base messages 后跑 `_run_tool_loop`，循环结束把**累计 messages（含工具结果）写回 `state["messages"]`** 再返回结果。
  3. 重试路径（校验失败且 `attempts < MAX_ATTEMPTS`）：若 `state["messages"]` 非空，则在其后追加一条 user 消息（内容为具体校验错误，`_FEEDBACK_HEADER` + `_format_errors`），**不带 tools** 直接 `client.llm_chat(messages)`；若为空则退化为现有 `[system, user]` 重建路径。
  4. 通过 `enable_tools` 形参或分支开关控制是否进入 `_run_tool_loop`；重试一律 `enable_tools=False`。
- 关键不变量：
  - 重试次数上限仍是 `MAX_ATTEMPTS=2`（至多 2 次生成请求），与「生成重试不增加额外调用轮次」契约一致。
  - 重试请求体须包含：上一次的具体校验错误 + 上一次上下文（含工具结果），使模型能针对性修正——这依赖上面的 messages 回写，而非仅关掉工具。
- 测试切口：`tests` 中 patch 入口是 `open_session`（见项目记忆，禁止 patch `list_tools`/`call_tool` 触发真实建连）；本变更的「无工具重试」路径应能在不触网前提下用 Fake repository / mock 模型验证，并断言重试请求不进入工具循环、且携带了上一轮 messages。

---

## D3. arq `job_timeout`（条件项）

- 位置：`backend/src/.../trip_use_cases.py:106` 附近 arq `Job` 配置（默认 300s）。
- 决策：**先做 D1+D2 重新实测**。
  - 若单次生成已压到 < 120s，300s 默认已有富余，**本项不做**。
  - 仅当实测仍逼近 300s 时，将 `job_timeout` 上调至 **600s**（同样建议环境变量 `GENERATION_JOB_TIMEOUT`，默认 300）。
- 已确认：`complete_generation` 已在 `trip_use_cases.py:103` 处 `except (Exception, asyncio.CancelledError)` 并写 `GENERATION_FAILED` + `publish(failed=True)`，**本变更无需改动该分支**；仅需在 D1/D2 改完后复核其仍成立（尤其 D2 改了 `_generate`/`_route` 后异常路径是否仍被该 except 覆盖）。

---

## D4. 前端进度诚实态（`conversation-flow-ui`）

- 现状：进度阶段由前端按固定节奏近似推进，走完后误显示完成，实际后端仍在生成。
- 落地：在 `conversation-flow-ui` 的「生成进度呈现」组件（`generation-progress-card.tsx`，其内部状态机复用 `lib/assistant/flow-state.ts`）中，当阶段清单按近似节奏走完、但 `status` 仍为 `PLANNING`（未收到 `GENERATED`）时，切换为诚实等待态：「仍在生成 · 已等待 Xs / 预计还需约 Ys」，不显示完成勾。
- **时间源决策（design 拍板）**：`已等待 Xs` 取**后端行程 `created_at`**，而非前端本地计时起点。理由：刷新 / 断线重连后本地计时归零会导致等待时长跳变，后端时间戳可保持一致。
  - **后端改动（本变更新增任务）**：当前 SSE 状态流负载（`trips.py:150` `_sse_event`）仅为 `{"trip_id","status"}`，**不含 `created_at`**；须在负载中补 `created_at`（`_status_stream` 在 `trips.py:149` 已 `get_trip`，对象自带 `created_at`，仅局部补字段）。同时评估是否同步在 trip 详情端点返回 `created_at`，供断线重连首屏直接计算已等待。
- 前端以 `now - created_at` 计算已等待；`预计还需约 Ys` 取粗略估算（例如 `max(0, 目标 120s - 已等待)`，向下取整），明确为「约」、不承诺精确。
- 纯逻辑可测：在 `flow-state.ts` 抽出纯函数覆盖「阶段走完 + 未终态 → 诚实等待态」分支，沿用既有前端 lib 纯逻辑测试方式。

---

## D5. 测试债与契约歧义

- 契约拍板：`get_trip` 对软删行程**抛 `TripNotFoundError`（返回 404）**，与 `trip-generation`「行程读取过滤软删除」需求一致（非返回 `None`）。
  - `test_delete_trip_soft_delete_hides_from_list`（test_trip_use_cases.py:456）：已验证为与契约不符的**陈旧断言**（get_trip 抛 `TripNotFoundError` 非返 None），改为断言抛错/404。
  - `test_get_with_messages_includes_trip_id`（test_conversation_repository.py:188）：同样失败，但**根因未核实**，可能是真实行为缺口（消息未带 trip_id）而非陈旧断言；须先查失败原因再决定改测试还是改实现，**不得与前者并案一刀切**。
- jsdom 限制：组件测试在本环境跑不了（`START_TIMEOUT=6e4` 硬编码），只能 `tsc --noEmit` + 纯逻辑测试 + 用户本地跑；design/tasks 须据此标注，不把组件测试列为本变更验证项。

---

## 验证策略

- 后端 `pytest` 覆盖：步数上限生效、校验重试不重跑工具循环（用 mock 模型/Fake 仓储，不触网）、降级行为。
- 前端 lib 纯逻辑测试覆盖进度态切换（含诚实等待态分支）。
- 真实端点冒烟：生成一段国内行程，实测 < 120s、高德限流减少、前端不再假完成。
- `basedpyright backend/src` 与 `tsc --noEmit` 通过。
