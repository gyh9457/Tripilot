## 1. 依赖与环境

- [x] 1.1 在 `backend/pyproject.toml` 添加 `langgraph>=1.0` 依赖;验证 `uv pip install --python .venv/bin/python "langgraph>=1.0"` 成功
- [x] 1.2 在 Python 3.14.3 下验证 langgraph 可用:构建最小 `StateGraph`(含条件边)并 `ainvoke` 成功;验证现有 `pytest tests/unit` 仍 42 passed(确认 `websockets` 降级无回归)

## 2. 输出契约

- [ ] 2.1 新增 `src/infrastructure/llm/schemas.py`:`ItemPlan` / `DayPlan` / `TripPlan`,`days` 为必填字段(缺失即校验失败);验证 `TripPlan.model_validate_json` 能解析样例 JSON,且缺 `days` 时抛 `ValidationError`
- [ ] 2.2 `prompts.py` 的 `SYSTEM_PROMPT` 改为「指令 + `TripPlan.model_json_schema()`」拼接,保持模块常量名不变;验证 `SYSTEM_PROMPT` 含 `days` 字段且可被 planner 原样 import

## 3. LangGraph 编排

- [ ] 3.1 新增 `src/infrastructure/llm/graph.py`:`PlanState`(trip / user_prompt / plan / errors / attempts)、`generate` 与 `validate` 节点、`_route` 条件边(校验通过 → END;未通过且 `attempts < 2` → generate;已用尽 → END);验证 `build_graph()` 可编译
- [ ] 3.2 `generate` 节点:调用 `client.llm_complete`(模块属性调用,便于 mock),用 `TripPlan.model_validate_json` 解析,失败时把 `ValidationError` 明细收进 `errors`;LLM 调用通过模块属性而非直接导入,保证测试可 patch
- [ ] 3.3 `validate` 节点:实现三条业务规则(days 非空、天数 == `date_range.num_days`、每天至少 1 个 item);验证单条规则失败均产生对应错误文案
- [ ] 3.4 重试时把 `errors` 明细拼进 user prompt(替换原 `_RETRY_SUFFIX` 的「请务必只输出合法 JSON」);验证第二次调用收到的 prompt 含首次的错误原因
- [ ] 3.5 `plan_itinerary(trip)` 运行图并在拿不到 plan 时抛 `ItineraryPlanError(errors)`;验证成功路径返回 `TripPlan`、失败路径抛异常且带错误列表

## 4. planner 改写

- [ ] 4.1 `planner.py` 改为调用 `plan_itinerary`,保留 `_parse_time` / `_parse_date` 做 `TripPlan → Trip.days` 映射,成功置 `draft`、失败置 `failed` 并上抛;类名 `LiteLLMItineraryPlanner` 与构造签名不变;验证 `dependencies.py` 与 `jobs/tasks.py` 无需改动
- [ ] 4.2 确认 LLM 调用次数不变:成功 1 次、一直失败 2 次;验证通过计数型 mock 断言

## 5. 测试

- [ ] 5.1 更新 `tests/unit/application/test_llm_planner.py`:mock 点改为 `client.llm_complete`;fixture `SAMPLE_JSON` 改为 3 天(与 `make_trip()` 的 2026-09-01~09-03 匹配)
- [ ] 5.2 保留并适配原有 5 个用例(解析成功 / 坏 JSON 重试 / 缺 days 重试 / 永久坏 JSON 失败 / 永久缺 days 失败)
- [ ] 5.3 新增用例:首轮天数不符 → 第二轮修正成功(断言调用 2 次且第二轮 prompt 含错误原因);天数永久不符 → 置 `failed` 并抛 `ItineraryPlanError`
- [ ] 5.4 验证 `pytest tests/unit` 全绿;basedpyright 对新增/改动文件 0 error

## 6. 收尾

- [ ] 6.1 归档本 change 到 `openspec/changes/archive/`,把 spec 增量并入 `openspec/specs/trip-generation/spec.md`
