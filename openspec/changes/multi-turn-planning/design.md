# multi-turn-planning 技术设计

## 这份文档解决什么（先读这段）

我们要把「单轮表单卡片搜集信息」改成「多轮对话式搜集 + 文本确认 + 分层呈现」。
方向已由 proposal.md 定下，具体行为由两份 spec 增量定下。本文档**只补「怎么做」里 3 个还没定、且带取舍的决策**。

四个决策的依赖顺序（按这个顺序读最顺）：

```
D1 累积状态放哪、怎么传   ── 地基：定数据契约
D2 新增 action 字段        ── D1 契约里的一个字段，定「补/改/确认」怎么表达
D3 前端何时算「收齐了」    ── 基于 D1/D2 的数据，决定走哪一步
D4 adapter 怎么落地 D1/D3  ── 前端代码怎么接
```

每个决策标题后都标了它对应 spec 里的哪条需求，方便实现时对照。

---

## Context（现状，一句话版）

现在是「一条消息 → 一次解析 → 一张表单卡片」的单轮模式：

- **前端**：`requirement-adapter.ts` 每轮只取最后一条用户消息，调 `/parse`；`conversation-input.tsx` 拿到结果渲染 `parsed-summary.tsx` 这张表单卡片（目的地/日期 input、兴趣 chips、预算/节奏选项、高级选项折叠、确认按钮），用户点按钮才调 `/create` 并硬跳详情页。
- **后端**：`/parse` → `ParseRequirementUseCase` → `LLMRequirementExtractor`，对单条文本做**一次** LLM 调用，完全不接收历史。
- **已具备的字段**：`RequirementParse` 已有 `intent: planning/inquiry/off_topic`，沿领域 VO → 表现层 schema → 前端类型透传。

> 关键缺口：后端不收历史（无法「补一条、改一条」），前端用表单卡片打断对话流。下面四个决策就是填这两个缺口。

---

## D1 — 前端每轮把历史需求回传给后端，合并交给 LLM

> 对应 spec：`requirement-parsing` 的「累积解析」+ `conversational-input` 的「桥接既有解析接口」

### 问题
多轮对话下，AI 要基于「之前聊过的 + 这次新说的」给出完整需求。历史存在哪、谁负责合并，是第一个要定的。

### 结论
**后端保持无状态，前端每轮把上一轮累积的完整需求原样回传，合并由后端 LLM 完成。**

### 契约（请求怎么变）
`/parse` 请求从 `{ text }` 扩为 `{ text, history }`：
- `history` = 上一轮累积的完整 `ParsedRequirement`（`null` 表示首轮）；
- 前端每轮把当前 `parsed` 直接回传，不做任何加工。

### 合并语义交给 LLM
新增/覆盖/保留哪个字段，由模型在「历史需求 + 新消息」基础上输出合并后的完整结构，**前端不写程序化 merge 规则**（`build_requirement_user_prompt` 在文本外附加一段序列化后的历史需求即可）。

### 为什么不选别的
- **备选 A（否决）：后端持会话状态**（会话表 + 会话 ID）。→ 引入持久化、过期清理、并发一致性，对当前 request/response 链路是过度工程，且解析不是长连接，无状态更契合。
- **备选 B（否决）：前端程序化 merge**。→ 「改预算」要覆盖 `budget_level` 却保留 `destination`，这种覆盖/保留语义对自然语言是模糊的，规则 merge 脆弱、易与 LLM 理解脱节。

### ⚠️ 注意：降级兜底
LLM 合并失败时（`model_validate_json` 抛错），现有 `except` 分支返回**空结构**——多轮下会把已累积信息清空。必须改为**保留历史值 + 标记缺失**，否则一次失败就丢全部进度。

---

## D2 — 新增独立 `action` 字段表示「补 / 改 / 确认」

> 对应 spec：`requirement-parsing` 的「解析结果附带动作信号」

### 问题
确认阶段用户说「预算改一万」「没问题」，后端要区分这是「在补充」「在修改」还是「确认生成」。这个信号放哪。

### 结论
**新增独立字段 `action: supplement / revise / confirm`，与已有的 `intent` 字段并列、不合并。**

### 契约（字段怎么透传）
`action` 沿既有链一路向下：`RequirementParse`（加字段）→ `ParsedRequirement`（加字段）→ `ParsedRequirementOut`（加字段）→ 前端 `ParsedRequirement` 类型。

### 两个字段的分工（不打架）
- `intent` 决定「**进不进**规划主流程」：`planning` 进，`inquiry`/`off_topic` 沿用 intent-aware-response 既有分流（离题计数等）。
- `action` 决定「主流程**内走哪步**」：补 / 改 / 确认。

### 为什么不选别的（否决：并入 intent 枚举）
若造 `planning_revise` 这类笛卡尔积：① 污染 `intent` 三值已锁定的语义（prompt 指令 + 测试都要改）；② `confirm` 是「操作」不是「意图」——用户说「没问题」时 `intent` 仍是 `planning`，两者本就正交，不可折叠。

### ⚠️ 坑：prompt 必须同步改
`REQUIREMENT_SYSTEM_PROMPT` 要新增 `action` 的自然语言定义 + 三值触发条件，并**显式说明 action 只在 planning 域内有效**，否则模型容易把「没问题」误标成 `inquiry`、或把 action 留空。（JSON Schema 由 Pydantic 自动生成，自然语言指引需手写。）

---

## D3 — 前端用「数据」判断处于收集还是确认，不写状态机枚举

> 对应 spec：`conversational-input` 的「多轮对话式信息搜集」「文本确认与就地修改」

### 问题
什么时候该追问、什么时候该输出确认总结？是用显式状态机（`collecting`/`confirming` 枚举）管，还是别的方式。

### 结论
**收集 / 确认阶段不设状态机枚举，直接由累积 `parsed` 的字段值推导。只有异步生成阶段保留显式状态。**

### 为什么从数据推导（而不是枚举状态）
- 「还缺哪些」= 当前 `parsed` 里为空的必填字段；「可确认」= 必填字段全非空。前端 `getMissingTokens` 已是这个模式。
- 显式状态机要和数据保持同步，正是本仓库 `missing_required` 快照漂移（UI 冻结）的历史教训。**从数据推导可根除这类同步 bug**。

### 生成阶段仍要显式状态
生成涉及异步 SSE 流 + 详情跳转，不是纯数据可推导，扩展现有 `submitting` 为生成态（生成中 / 完成 / 失败）。

### 澄清：规范里的状态机是什么
spec 文档里的 `idle → collecting → confirming → generating → done` 是**给人看的描述性模型**，不作为代码里的状态枚举落地——代码里只有「数据推导 + 生成态」两样东西。

---

## D4 — adapter 用 ref 读历史、识别 confirm 时通知组件创建

> 对应 spec：`conversational-input` 的「桥接解析接口」「确认复用创建接口」「分层结果呈现」

### 问题
D1 要求前端每轮回传历史，但 adapter 的 `run` 是异步生成器，怎么拿到「最新的」累积值？confirm 后谁触发创建？

### 结论与做法
- **读历史用 ref**：复用现有 `getOffTopicStreak` 的「ref + 注入 handler」模式。组件用 `ref` 持有累积 `parsed`，adapter 经新增的 `getHistory: () => ParsedRequirement | null` 在 `run` 内读取，作为 `history` 传给 `/parse`。
  - 为什么必须 ref：`run` 是异步生成器，闭包捕获的是 `useMemo` 创建时的旧 state，直接读 React state 会拿过期值（这正是 `offTopicStreak` 当初用 ref 的原因）。
- **confirm 触发创建交给组件**：adapter 识别 `action === "confirm"` 且累积完整时，经 `onConfirmRequested` 通知组件层执行创建；`setSubmitting` / `api.trips.create` / `router` / 错误处理都留在组件层（这些是 React 关注点，adapter 只做「解析 + 回显」）。
- **结果呈现不再硬跳**：创建成功后不再 `router.push` 详情页，而是产出 inline 摘要回执卡（目的地 / 日期 / 天数 / 一句话概括 + 「查看完整行程」入口），点击才进详情，对话历史保留。

---

## 风险与缓解

| 风险 | 后果 | 缓解 |
|------|------|------|
| `action` 误判 | 「没问题」被标成 `supplement`（多问一轮）/「改预算」被标成 `confirm`（过早生成） | prompt 明确定义三 action 触发词与优先级；action 是软信号，最坏多问一轮；补跨 action 类别的解析测试 |
| 历史字段丢失 | LLM 合并遗漏未提及字段 | D1 降级兜底保留历史值；测试覆盖「只改一个字段、其余保留」 |
| 前后端 schema 漂移 | 前端 `ParsedRequirement` 与后端 `ParsedRequirementOut` 字段不一致 | `history` 复用同一 schema；两端类型手写，需契约测试同步 |
| prompt 与 schema 漂移 | 模型不填 `action` | D2 的坑作为显式任务项；测试断言跨 action 类别 `action` 非空 |
