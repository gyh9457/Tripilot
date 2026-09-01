## Why

行程生成目前是「一次 prompt → `json.loads` → 解析失败就原样重发一次」的线性调用(`infrastructure/llm/planner.py:55-72`)。它有两个硬伤:

1. **格式靠 prompt 约束**:输出契约写在字符串里,与解析代码(`_parse_item` / `_parse_day`)各写各的,改一处忘一处;`except Exception` 兜住一切,拿不到可读的错误信息。
2. **重试不带信息**:失败后只是把同一句 prompt 再发一遍并追加「请务必只输出一个合法 JSON 对象」,不告诉模型上次错在哪。而真正常见的问题恰恰是**结构上合法但业务上不合理**(天数对不上、某天为空),这类问题当前会被直接接受并写库。

需要把「生成 → 校验 → 带着错误原因修正」这条链路显式化,而不是塞在一个 `try/except` 里。

## What Changes

- 新增 `infrastructure/llm/schemas.py`:用 Pydantic 定义 `TripPlan` / `DayPlan` / `ItemPlan`,作为**与 LLM 之间的输出契约**,替掉 `json.loads` 与手写的宽松解析。
- `SYSTEM_PROMPT` 改为由 `TripPlan.model_json_schema()` 生成,保证 prompt 与解析契约不会漂移。
- 新增 `infrastructure/llm/graph.py`:用 LangGraph `StateGraph` 编排 `generate` / `validate` 两个节点与一条条件回退边 —— 校验不通过时,把**具体错误原因**拼进 prompt 重新生成,最多 2 次尝试后放弃。
- `infrastructure/llm/planner.py` 改为运行该图,负责 `TripPlan → Trip.days` 的映射与 `draft` / `failed` 状态迁移。

**行为不变的部分**(刻意在本次不做):

- `ItineraryPlanner` 接口与 `LiteLLMItineraryPlanner` 类名不变,domain 层零改动,调用方(`TripUseCases`、`dependencies.py`、`jobs/tasks.py`)无感。
- LLM 调用次数不变:成功 1 次,重试后最多 2 次 —— 不引入额外的 LLM 往返,不延长生成延迟。
- 不引入 checkpointer / 中断 / 对话式调整,不拆分「候选 POI → 校验富化 → 编排」多节点图(暂无真实 POI API 可接)。

## Capabilities

### Modified Capabilities

- `trip-generation`: 生成结果从「解析成功即接受」改为「结构 + 业务双重校验,未通过则带错误原因自我修正」。

## Impact

- **后端**:新增 `infrastructure/llm/schemas.py`、`infrastructure/llm/graph.py`;重写 `infrastructure/llm/planner.py`;改 `infrastructure/llm/prompts.py`;`pyproject.toml` 新增 `langgraph` 依赖。
- **测试**:`tests/unit/application/test_llm_planner.py` 更新(mock 点从 `planner` 模块属性改为 `client` 模块属性,fixture 改为与日期区间匹配的 3 天,新增业务校验失败重试用例)。
- **依赖**:新增 `langgraph`(传递依赖 `langchain-core`、`orjson` 等)。
- **API / 数据模型**:无变化,无需迁移。
