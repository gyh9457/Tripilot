## Context

后端为 DDD 四层,`ItineraryPlanner`(domain 接口)当前由 `LiteLLMItineraryPlanner` 实现:`generate()` 拼 prompt → `llm_complete` → `json.loads` 宽松解析,失败原样重试一次。LLM 客户端(`client.py` 的 `llm_complete`)已抽好可直接复用;domain 的 `Trip`/`Day`/`TripItem` dataclass、`DateRange.num_days`、`TripStatus` 均已就绪。

## Goals / Non-Goals

**Goals:**

- 输出契约单一来源:Pydantic 模型同时驱动 prompt 与解析,不再两份手写。
- 校验失败时把**具体错误原因**喂回模型,而不是重复喊「请输出 JSON」。
- 让「生成 → 校验 → 修正」这条控制流在图里显式可见,便于后续加节点。

**Non-Goals:**

- 不做多节点规划图(候选 POI → 校验富化 → 编排 → 自检):当前没有真实 POI / 天气 API 可接,预搭空壳等于臆测性编码。
- 不引入 checkpointer、Redis 持久化、人在回路 / 对话式调整:留到真正做多轮修改时。
- 不增加 LLM 调用次数、不改用 `response_format` 强约束输出(见 Decision 2)。
- 不改 `ItineraryPlanner` 接口、不重命名实现类、不动 domain 层。

## Decisions

### 1. 编排层选 LangGraph,不用 Deep Agents

- Deep Agents 是 LangGraph **之上**的应用封装,卖点是最大自主性(todo / 虚拟文件系统 / 子 agent / 长期记忆),面向长周期开放式任务;行程规划是一次性、结构化、跑在 arq 的批量任务,要的是**确定性与可复现**,自主性越高越不可控。
- LangChain `create_agent` 给的是「模型自主决定下一步」的循环,而本方案回退边是确定的(校验不过就重试 N 次),无需模型判断。
- 取舍:引入 `langchain-core` 等传递依赖,换来控制流显式化 + 后续加节点/checkpoint 零迁移成本。

### 2. 用 Pydantic 模型解析,暂不改 `response_format`

- 做法:`llm_complete` 仍返回字符串,`TripPlan.model_validate_json(raw)` 负责解析;同时把 `TripPlan.model_json_schema()` 拼进 `SYSTEM_PROMPT`,让模型照着契约输出。
- 理由:`response_format` 需按 provider 做能力探测与降级,会显著扩大改动面;而「schema 进 prompt + Pydantic 解析」对任意模型都成立,且报错信息正是回退所需。
- 取舍:仍依赖模型自觉遵守格式(约束更强了)。这是主要残余风险,后续接入支持 structured output 的模型时可平滑升级,图结构不变。

### 3. 图只有两个节点 + 一条条件回退边

```
START → generate → validate ─┬─(校验通过)──────→ END
                             ├─(未通过 且 attempts < 2)→ generate
                             └─(未通过 且 已用尽)──────→ END
```

- 理由:本次只解「重试不带信息」,最小充分解即一个回退边;POI/富化等节点等真实 API 再加,现在加了也是空壳。
- 状态用 `TypedDict`:`trip`、`user_prompt`、`plan`、`errors`、`attempts`。不使用 checkpointer,故状态无需可序列化。
- 失败语义放在图外:`plan_itinerary()` 拿不到 `plan` 时抛 `ItineraryPlanError`(携带收集到的错误列表),由 planner 置 `failed` 并向上抛。这样图本身是纯函数式的「产出校验过的 TripPlan」,不掺杂实体状态迁移。

### 4. 业务校验规则只上三条

- `days` 非空
- 天数与 `trip.date_range.num_days` 相等
- 每天至少 1 个 item

- 理由:这三条是「行程天数对不上 / 某天是空的」这类**用户能直接看出来**的硬伤。
- 刻意不做:不校验每天 3-5 项(prompt 建议值,但 2 项或 6 项也可能是合理行程,过严会白白消耗重试)、不做时间重叠与营业时间校验(需要可靠的时间推理,误判成本高)。

## Risks / Trade-offs

- [模型不遵守 schema → 两次尝试都失败 → 行程置 failed] → 与现状一致(现也是两次都失败就 failed),不劣化;错误信息现在可读,便于排查。
- [业务校验过严 → 合理行程被拒] → 只上三条最保守的规则,且失败会把原因回传给模型让它自行修正。
- [langgraph 传递依赖较多] → 实测在 Python 3.14.3 下安装与执行均正常;注意它会把 `websockets` 从 17.0.1 降到 16.1.1,已跑全量单测确认无回归(42 passed)。
- [图状态里放不可序列化的 `Trip` 实体] → 当前无 checkpointer,不触发序列化;将来接 checkpointer 时需改为在状态里只放 id 或可序列化快照。

## Migration Plan

- 无数据迁移,无 API 变化。
- 回滚:恢复 `planner.py` 旧实现与 `prompts.py` 常量即可,`schemas.py` / `graph.py` 为新增文件,删除无副作用;`langgraph` 依赖可一并移除。
