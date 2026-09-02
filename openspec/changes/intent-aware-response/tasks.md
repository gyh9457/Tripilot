## 1. 后端意图信号透传（D1）

- [ ] 1.1 在 `RequirementParse`（`backend/src/infrastructure/llm/schemas.py`）新增 `intent: Literal["planning","inquiry","off_topic"]` 字段，并验证 `RequirementParse.model_json_schema()` 输出含该字段
- [ ] 1.2 改写 `REQUIREMENT_SYSTEM_PROMPT`（`backend/src/infrastructure/llm/prompts.py` L46）的自然语言指令：删除"不要另立意图分类"，改为定义三个意图值及其触发条件（D1 的坑，遗漏会导致 intent 永远为空）
- [ ] 1.3 在 `ParsedRequirement` 领域 VO（`backend/src/domain/value_objects/requirement.py`）新增 `intent` 字段（默认 `planning`）
- [ ] 1.4 在 `LLMRequirementExtractor.parse`（`backend/src/infrastructure/llm/requirement_parser.py`）将 `plan.intent` 映射进返回的 `ParsedRequirement`；解析异常分支同样赋予默认 `intent`
- [ ] 1.5 在 `ParsedRequirementOut`（`backend/src/presentation/schemas/trips.py`）新增 `intent` 字段，并在 `from_domain` 中透传 `parsed.intent`
- [ ] 1.6 运行后端类型检查（`basedpyright` / `pytest`）确认链路无报错：schema → VO → 表现层透传贯通

## 2. 前端意图消费（D3/D4/D5）

- [ ] 2.1 在前端 `ParsedRequirement` 类型（`frontend/src/types/index.ts`）新增 `intent: "planning" | "inquiry" | "off_topic"`，与后端字面量联合保持一致（D1 枚举漂移风险）
- [ ] 2.2 在 `requirement-adapter.ts` 将硬编码的"已为你解析需求"助手文本改为按 `parsed.intent` 选择：planning 保留原句、inquiry 引导搭行程、off_topic 由 `conversation-input` 传入的 streak 决定软引导或边界声明
- [ ] 2.3 在 `ConversationInput`（`conversation-input.tsx`）新增 `offTopicStreak` 局部状态：onParsed 中 `intent === "off_topic"` 自增、否则重置为 0；同时新增独立 `offTopicNotice` 状态，不复用 `parseError`（D4）
- [ ] 2.4 将离题引导文案（首轮软引导 / 连续两轮边界声明）经适配器或回调注入助手消息与 `offTopicNotice`；离题时保持 `parsed` 不变、不展示空误导摘要（D5）

## 3. 测试

- [ ] 3.1 后端：扩展解析契约测试，断言 `parse` 对旅行规划/旅行咨询/明显离题三类输入返回正确 `intent`（覆盖 D1 三种枚举及 prompt 改写生效）
- [ ] 3.2 前端：为 `ConversationInput` 的离题计数与重置加测试（连续两轮离题触发边界、转回旅行后重置），并验证 `offTopicNotice` 与 `parseError` 互不串扰（D3/D4）
- [ ] 3.3 前端：为适配器按意图选择回复文本加测试（planning/inquiry/off_topic 各自文案正确，离题不出现"已为你解析需求"）

## 4. 规范措辞验证（D6）

- [ ] 4.1 核对 spec 三处 MODIFIED 的缺失项措辞（"依据当前已填入的字段值推导"）与实现一致：确认 `getMissingTokens(parsed)`（`parsed-summary.tsx` L146、`conversation-input.tsx` L69）确为当前值推导，无残留 `parsed.missing_required` 驱动的 UI 判定（D6，纯验证无代码改动）
