## Context

现状链路：`conversation-input.tsx` 仅把最后一条用户文本经 `api.trips.parse({ text })` 送出；后端 `LLMRequirementExtractor.parse` 对 `RequirementParse` schema 做**单次** LLM 调用，结果经 `ParsedRequirement`（领域 VO）→ `ParsedRequirementOut`（表现层 schema）透传。适配器把助手回复**硬编码**为"已为你解析需求,请确认下方摘要后生成行程。"，与内容无关；`parseError` 同时承载"解析失败"与"生成失败"两种语义。动机与根因见 proposal.md - Why，需求见 specs/conversational-input/spec.md。

## Goals / Non-Goals

**Goals:**
- 在解析结果上附加意图信号，并据此改变助手回应语气。
- 修正空解析/离题时谎称"已为你解析需求"的误导回复。
- 前端追踪连续离题轮次，并在阈值处升级为边界声明。

**Non-Goals:**
- 多轮上下文累积 / 整段对话重解析（属独立的 multi-turn-refinement 范畴）。
- 持久化 intent（仅作本次响应的瞬态元数据）。
- 多 agent 通用路由。

## Decisions

**D1 — 意图判定合并进既有 `/parse` 单次往返。**
在 LLM 输出 schema `RequirementParse`（`infrastructure/llm/schemas.py`）新增 `intent: Literal["planning","inquiry","off_topic"]`。字段沿既有透传链一路向下：`RequirementParse` → `ParsedRequirement`（领域 VO，加字段）→ `ParsedRequirementOut`（表现层 schema，加字段 + `from_domain` 透传）→ 前端 `ParsedRequirement` 类型。
- *坑*：`REQUIREMENT_SYSTEM_PROMPT` 当前第 46 行指示模型"不要另立意图分类"。**必须同步改写这条自然语言指令**，定义三个意图值及其触发条件，否则模型永远不会填充 `intent`。JSON Schema 部分由 Pydantic 模型自动生成、会随之更新，但自然语言指引需显式改。
- *备选*：独立 `/intent` 接口。否决——会让 LLM 往返与成本翻倍，且意图恰在已调用 parse 时就需要。
- *理由*：零额外延迟/成本，复用既有校验与透传。

**D2 — intent 是枚举而非布尔。**
`planning` / `inquiry` / `off_topic` 支撑三种差异化回应；布尔只能做放行/拒绝的门，已被 proposal 明确否决。

**D3 — 离题渐进计数仅在前端局部状态。**
`ConversationInput` 持有 `offTopicStreak` 计数器。在 `onParsed` 中：`parsed.intent === "off_topic"` 则自增；`intent` 为 `planning`/`inquiry`（用户回到旅行）则重置为 0。阈值 = 2（spec 规定）。放在组件 state，不进 store、不进适配器（适配器对 streak 保持无状态），因为这是单页呈现关切。

**D4 — 离题边界提示使用独立于 `parseError` 的状态。**
新增独立的 `offTopicNotice: string | null` 状态。`parseError` 保留其既有两种语义（解析失败、生成失败），不被离题复用。离题时**不**用空/误导摘要填充 `parsed`：保持 `parsed` 不变（保留任何进行中的编辑），仅通过助手消息 + `offTopicNotice` 给出引导。理由：两类提示要求用户动作不同（"换种说法" vs "我只做旅行规划"），不应共用一个状态/文案。

**D5 — 助手回复文本改为依意图选择（替换硬编码串）。**
把适配器的 `yield` 文本改为按 `parsed.intent` 选择的助手：
- `planning` → 保留"已为你解析需求,请确认下方摘要后生成行程。"
- `inquiry` → 引导向"搭行程"（"这只是咨询,需要的话我可以帮你排个行程"）
- `off_topic` 且 streak < 2 → 以旅行规划视角软重定向
- `off_topic` 且 streak ≥ 2 → 明确边界声明

这同时也是 proposal"撒谎"根因的具体修复：空解析/离题时绝不发出"已为你解析需求"。

**D6 — 三处 `missing_required` 措辞修正是文档层面。**
代码早已通过 `getMissingTokens(parsed)` 从当前字段值推导缺失（`parsed-summary.tsx` L146、`conversation-input.tsx` L69）。spec 的 MODIFIED 项只是把能力文档措辞对齐实现；本 change 中**无对应行为代码变更**。

## Risks / Trade-offs

- [意图误分类] → 回应语气不对。→ 缓解：intent 只是语气软信号、不是门，最坏情况是回复略偏，绝不拒绝用户；枚举 + schema 约束稳住输出；补足断言 `intent` 被填充的解析测试。
- [遗忘改写 prompt 指令] → 模型永不设 `intent`（保持默认/None）。→ 缓解：D1 的坑作为显式任务项跟踪；测试断言跨意图类别 `intent` 非空。
- [后端 Literal 与前端的枚举漂移] → 运行时不匹配。→ 缓解：前端 `ParsedRequirement.intent` 类型同为字面量联合；类型系手写（非生成）需手动同步，并由契约测试覆盖。
