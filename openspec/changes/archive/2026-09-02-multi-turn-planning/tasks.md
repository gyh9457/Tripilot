# Tasks

## 1. 后端：累积解析契约（D1）

- [ ] 1.1 在 `ParseRequirementIn`（`backend/src/presentation/schemas/trips.py`）新增可选 `history: ParsedRequirement | None = None` 字段，接收前端回传的上轮累积需求
- [ ] 1.2 `ParseRequirementUseCase.parse(text, history=None)` 签名扩展并透传 `history` 至 extractor
- [ ] 1.3 `LLMRequirementExtractor.parse(text, history=None)` 接收 `history`，非空时将其序列化后附加进 `build_requirement_user_prompt` 的上下文（合并语义交给 LLM，不写程序化 merge）
- [ ] 1.4 验证：后端解析契约测试——给定 `history`（目的地=成都、天数=5）+ 新消息「预算改 6000」，断言返回合并后完整结构（`budget` 被覆盖、`destination`/`days` 保留）；运行 `basedpyright` 确认链路无报错

对应 spec: requirement-parsing（累积解析）

## 2. 后端：action 字段与 prompt 改写（D2）

- [ ] 2.1 在 `RequirementParse`（`backend/src/infrastructure/llm/schemas.py`）新增 `action: Literal["supplement","revise","confirm"]`（默认 `supplement`）
- [ ] 2.2 改写 `REQUIREMENT_SYSTEM_PROMPT`（`backend/src/infrastructure/llm/prompts.py`）：新增 `action` 三值自然语言定义 + 触发条件，并**显式说明 action 只在 `planning` 域内有效**（遗漏会导致「没问题」被误标 `inquiry` 或 action 留空）
- [ ] 2.3 在 `ParsedRequirement` 领域 VO（`backend/src/domain/value_objects/requirement.py`）新增 `action` 字段（默认 `supplement`）
- [ ] 2.4 `LLMRequirementExtractor.parse` 将 `plan.action` 映射进返回的 `ParsedRequirement`
- [ ] 2.5 在 `ParsedRequirementOut`（`backend/src/presentation/schemas/trips.py`）新增 `action` 字段并在 `from_domain` 透传
- [ ] 2.6 验证：运行后端类型检查确认 `schema → VO → 表现层` 透传贯通；解析测试断言三类输入返回正确 `action`

对应 spec: requirement-parsing（动作信号）

## 3. 后端：降级兜底（D1 注意项）

- [ ] 3.1 修改 `LLMRequirementExtractor.parse` 的 `except` 分支：合并失败时保留 `history` 值 + 标记缺失，而非返回空结构（多轮下空结构会清空已累积信息）
- [ ] 3.2 验证：单测——LLM 抛错时返回 `history` 原值（必填字段非空）、不丢累积信息

## 4. 前端：类型与 adapter 改造（D1 / D2 / D4）

- [ ] 4.1 在前端 `ParsedRequirement` 类型（`frontend/src/types/index.ts`）新增 `action: "supplement" | "revise" | "confirm"`，与后端字面量联合一致（枚举漂移风险）
- [ ] 4.2 在 `api.trips.parse` 请求类型新增 `history: ParsedRequirement | null` 字段
- [ ] 4.3 `requirement-adapter.ts` 新增 `getHistory: () => ParsedRequirement | null` handler（组件用 `ref` 注入累积 `parsed`），`run` 内读取并随 `text` 一并传给 `/parse`（用 ref 避免异步生成器捕获过期 state）
- [ ] 4.4 adapter 识别 `action === "confirm"` 且累积完整时经 `onConfirmRequested` 通知组件层执行创建；创建逻辑（`setSubmitting` / `api.trips.create` / `router` / 错误处理）留在组件层
- [ ] 4.5 验证：adapter 透传 `history` 单测；`action === "confirm"` 触发 `onConfirmRequested` 单测

对应 spec: conversational-input（桥接解析接口、确认复用创建接口）

## 5. 前端：移除表单卡片 + 多轮搜集 / 文本确认（D3）

- [ ] 5.1 删除 `parsed-summary.tsx` 表单卡片；`conversation-input.tsx` 移除其渲染与 `onParsed` 卡片驱动；保留快捷起始场景卡片（亲子/蜜月等模板仍填入输入框触发解析），移除高级选项折叠交互（相关偏好改由对话文本表达）
- [ ] 5.2 多轮搜集：收集阶段基于当前 `parsed` 字段值（复用 `getMissingTokens`）推导追问项，助手消息一次性列出缺口、允许部分回答、只追问剩余项
- [ ] 5.3 文本确认：必填字段全非空时输出自然语言总结消息，支持用户一句话就地改（改后重新解析、回到确认态）
- [ ] 5.4 清除 `missing_required` 快照驱动的 UI 判定（参照 D3 历史教训）：确认禁用 / 高亮一律从当前 `parsed` 推导，不复用后端一次性快照字段
- [ ] 5.5 验证：交互验证——首轮列缺口、部分回答后只追问剩余、字段齐后出确认总结、一句话可就地改；确认无残留 `parsed.missing_required` 快照判定

对应 spec: conversational-input（多轮搜集、文本确认、REMOVED 表单卡片）

## 6. 前端：分层结果呈现（D4 结果呈现）

- [ ] 6.1 `conversation-input.tsx` 移除 `handleConfirm` 内的 `router.push` 硬跳转详情页
- [ ] 6.2 新增 inline 摘要回执卡组件（目的地 / 日期 / 天数 / 一句话概括 + 「查看完整行程」入口），创建成功后产出于对话流、点击才进详情，对话历史保留
- [ ] 6.3 验证：确认生成后对话内出现摘要卡、对话历史保留、点击进详情、不再自动硬跳

对应 spec: conversational-input（分层结果呈现）

## 7. 测试

- [ ] 7.1 后端：累积解析跨轮合并（历史 + 新消息）、`action` 三值、降级兜底保留 `history`、历史字段保留——单测覆盖
- [ ] 7.2 前端：adapter 透传 `history`、`action==="confirm"` 触发 `onConfirmRequested`、按 `intent`/`action` 选择回复——单测覆盖
- [ ] 7.3 前端：`ConversationInput` 移除卡片后的交互集成测试（多轮追问、文本确认、一句话就地改）

## 8. 规范措辞验证

- [ ] 8.1 核对 spec 的「缺失判定从当前字段值推导」与实现一致：确认 `getMissingTokens(parsed)` 为当前值推导、无残留 `parsed.missing_required` 驱动的 UI 判定（纯验证，无代码改动）
