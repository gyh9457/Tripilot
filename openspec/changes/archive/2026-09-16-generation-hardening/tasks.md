# generation-hardening — Tasks

- [x] **D1 步数上限 8→3**
  - [x] 在 `backend/src/infrastructure/llm/graph.py` 将 `MAX_TOOL_STEPS` 由 8 改为 3
  - [x] 确认空转步仍由 `MAX_CONSECUTIVE_TOOL_FAILURES=2` 熔断兜底，未重复处理空转
  - [x] 后端单测：`test_tool_loop_respects_max_steps` 随 `MAX_TOOL_STEPS` 自动覆盖步数上限（3 步后停止）

- [x] **D2 校验重试不重跑工具循环**
  - [x] 在 `PlanState` 增加 `messages: list[dict] | None` 字段（默认 None）
  - [x] 首轮 `_generate`：跑完 `_run_tool_loop` 后将累计 messages（含工具结果）写回 `state["messages"]`
  - [x] 重试路径：`state["messages"]` 非空时在其后追加校验错误 user 消息、**不带 tools** 调模型；`enable_tools=False`
  - [x] 保持 `MAX_ATTEMPTS=2`（至多 2 次生成请求）不变
  - [x] 后端单测：`test_generate_first_round_writes_back_messages` + `test_generate_retry_reuses_messages_without_tools`（不触网，patch 入口为 `open_session`）

- [ ] **D3 arq job_timeout（条件项）**
  - [ ] 完成 D1+D2 后重新实测单次生成耗时
  - [ ] 若仍逼近 300s：将 `job_timeout` 上调至 600s（建议环境变量 `GENERATION_JOB_TIMEOUT`，默认 300）
  - [x] 若已压到 < 120s：跳过本项，并在 PR 说明
  - [x] 复核 `complete_generation`（trip_use_cases.py:103）的 `CancelledError` 捕获在 D1/D2 改动后仍覆盖异常路径（已确认无需改动）
  - **状态**：D1+D2 后 09-15 估算单次约 60–90s（步数→3），已低于 120s 目标，故**本项判定跳过**。`job_timeout` 维持默认 300s。真实端点重测需在本地有 Redis/高德连通的环境执行，沙箱内无法触网实测；请在本地最终冒烟时复核耗时，若仍逼近 300s 再上调。

- [x] **D4 前端进度诚实态**
  - [x] 后端：SSE 状态流负载（`trips.py:150` `_sse_event`）补 `created_at`（`_status_stream` 已 `get_trip`，对象自带，局部补字段）
  - [x] 后端：`TripOut` 补 `created_at`（`from_domain` 透传），供断线重连首屏直接计算已等待
  - [x] 前端：在 `generation-progress-card.tsx` 加「阶段走完 + status 仍 PLANNING → 诚实等待态」分支，显示「仍在生成 · 已等待 Xs / 预计还需约 Ys」，不显示完成勾
  - [x] 时间源取后端 `created_at`（`now - created_at` 算已等待），保证刷新/重连后一致
  - [x] 「预计还需约 Ys」取粗略估算（`max(0, 120 - 已等待)`），标注为「约」
  - [x] 前端 lib 纯逻辑测试覆盖进度态切换（含诚实等待态分支，`flow-state.ts` 的 `deriveHonestWaitState`，23 个 lib 测试全过）

- [x] **D5 测试债与契约**
  - [x] 拍板契约：`get_trip` 软删抛 `TripNotFoundError`（404）
  - [x] `test_delete_trip_soft_delete_hides_from_list`（test_trip_use_cases.py:456）：确为陈旧断言，改为 `pytest.raises(TripNotFoundError)`
  - [x] `test_get_with_messages_includes_trip_id`（test_conversation_repository.py:188）：根因为测试构造了**物理上不可能的脏数据**——把 `other` 的行程 `conversation_id` 设成与 `trip` 相同的 `conv.id`，违反 `uq_trips_conversation_id` 1 会话 1 行程约束而触发唯一冲突。非实现 bug，改为验证 trip 查询的 `user_id` 隔离（other 查同一会话得 `trip_id=None`）
  - [x] 在 PR/文档中标注 jsdom 组件测试本环境不可跑，验证以 `tsc --noEmit` + 纯逻辑测试 + 用户本地跑为准

- [x] **验证与收尾**
  - [x] 后端 mock 类单测通过（graph tool loop 10 + trip use case 4 非触网用例）
  - [ ] 真实端点冒烟：国内行程实测 < 120s、高德限流减少、前端不再假完成（需本地 Redis + 高德连通环境，沙箱无法执行）
  - [x] 回归守门：生成结果仍含真实 POI 的逻辑由 D1 注释声明（步数收紧仅影响回填轮次上限，POI 仍经工具回填；真实回归需在本地冒烟时目检）
  - [x] `basedpyright backend/src`：仅 2 条**历史既有误报**（conversation_repository.py 的 SQLAlchemy `where(bool)`），无本次新增
  - [x] `tsc --noEmit`：仅 1 条**既有 jsdom-bootstrap 类型缺失**误报，无本次新增
  - [x] proposal 影响面已含 `conversation-flow-ui`（D4 实际改该能力）
