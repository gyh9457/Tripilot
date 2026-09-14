## Why

「查看行程」入口的语义是「看行程」，但其落点页（`/conversations/[id]?readonly=1`）当前渲染的是「对话回放」——既呈现消息气泡、又呈现行程时间线。这与入口语义错位，用户点「查看行程」后看到一屏对话气泡，体感不符。

更关键的是，本次对话流修复后（`conversation-input.tsx` 把方案内联进 Thread 滚动流），续聊态（`/conversations/[id]` 去掉 readonly）已经完整呈现「消息历史 + 内联方案 + 可微调输入区」。只读回放页能做的，续聊态全都能做，二者仅差一个输入区，能力几乎重合——只读页沦为冗余中间页。

画布上「行程详情」（页 6，`3:49`）本就是独立的行程详情形态，应当是「查看行程」的落点。因此把只读落点收敛为「只呈现行程内容」的纯行程视图，删除 D6 对话回放能力（其唯一入口就是「查看行程」，收敛后不再有入口，按 YAGNI 一并移除）。

## What Changes

- **「查看行程」落点改为纯行程视图**：只读视图仅渲染该会话关联行程的结构化时间线（按天的行程项）与行程标题（`{城市} {N} 日游`，由 `deriveConversationTitle` 派生，与续聊头部同源），不渲染任何对话消息气泡，也不提供输入区。
- **删除 D6 对话回放能力**：移除消息列表渲染、`GENERATION_FAILED` 只读气泡等非行程呈现；「返回会话」链接保留（指向去掉 readonly 的续聊态，使对话历史可在此回看与微调）。
- **空态统一**：会话未关联行程，或关联行程但 `days` 为空（如 PLANNING 态）时，统一呈现「该会话尚未生成行程」提示，不渲染空白或消息。空态判定为 `!trip || trip.days.length === 0`。
- **加载骨架屏对齐**：loading 态原渲染对话气泡骨架，改为时间线 / 中性骨架，避免纯行程视图加载时仍出现一排气泡。
- **行程区块标题保留**：时间线上方保留「行程方案」h2 作为区块标签（与 h1 行程标题不冲突，仅作分区）。
- **数据获取收敛**：只读视图当前 fetch 整个 conversation（含 messages）仅为取 `trip_id`；纯行程后可改为仅取关联行程（或保留 get 仅消费 `trip_id`），不再使用 messages 字段。具体取数方式在 design 阶段定。
- **其余不变**：入口位置、链接地址（`/conversations/[id]?readonly=1`）、侧边栏选中态判定（含只读态点当前会话返回续聊的特殊处理）、续聊视图的内联方案与微调闭环均不变。

## Capabilities

### Modified Capabilities

- **`conversation-flow-ui`**
  - Requirement「会话头部呈现标题与生成状态」→ Scenario「点击入口进入只读行程视图」(spec 第 45–48 行) 的 THEN：
    - 原：`进入该会话的只读行程视图，对话历史保留，且该视图不呈现输入区`
    - 改：`进入该会话的只读行程视图，仅呈现行程内容（不渲染对话历史），且不呈现输入区`

- **`conversation-list-ui`**
  - **Purpose**（spec 第 3–4 行）：删除「并提供只读回放视图，使规划对话可被持久化浏览与回溯」，改为「会话关联行程时提供『查看行程』入口，跳转至该会话的只读行程视图（仅呈现行程内容）」。消息持久化到会话的表述保留。
  - Requirement「会话只读回放呈现消息与行程」→ 重命名为「会话只读视图呈现关联行程」，内容收敛为「只读视图只呈现关联行程的结构化内容，不再渲染消息历史」。其 scenario 级变更：
    - 「打开会话渲染历史」(第 47–50 行) → **删除**（只读视图不再渲染消息历史）。
    - 「关联行程时呈现行程内容」(第 52–55 行) → 保留，但删除「并提供『查看行程』入口，点击跳转至该行程详情」一句（该入口在会话头部，只读视图本身即行程视图，不再内嵌跳转）。
    - 「未关联行程时仅呈现消息」(第 57–60 行) → **重写**为：WHEN 所打开的会话未关联行程 THEN 视图呈现「该会话尚未生成行程」提示，不渲染消息历史、不呈现行程区块。

- **`conversation-session`**
  - Requirement「只读会话视图渲染行程时间线」(spec 第 133–145 行)：
    - Requirement 描述中的「而非仅以文本气泡呈现历史对话」→ 改为「且不呈现对话历史消息」。
    - Scenario「只读模式渲染时间线」(第 137–140 行) THEN：「渲染该行程的结构化行程时间线（按天的行程项），不局限于文本消息气泡」→ 改为「渲染该行程的结构化行程时间线，且不渲染对话消息」。
    - Scenario「只读模式不渲染输入区」(第 142–145 行) THEN 中的「仅呈现行程内容与历史消息」→ 改为「仅呈现行程内容（不渲染对话历史消息）」。

### Reused Capabilities（不改动）

- 续聊视图（`conversation-input.tsx` 的内联方案与微调输入区）已覆盖对话历史与微调，本变更不重新定义其形态。
- `conversation-list-item` / `app-sidebar-ui` 的导航与入口判定不变（含只读态点当前会话返回续聊的特殊处理）。
- 消息类型枚举 `GENERATION_FAILED`（`conversation-session`「会话消息类型字段」）保留，仅只读视图不再消费其气泡；续聊态的失败气泡不受影响。

## Impact

- `frontend/src/components/conversations/conversation-detail.tsx`：
  - 移除消息列表渲染、`GENERATION_FAILED` 气泡与「对话回放」标题逻辑；改取关联行程并以 `deriveConversationTitle` 派生标题（`{城市} {N} 日游`），保留「行程方案」h2 区块标签与 `DayTimeline`；
  - 空态判定改为 `!trip || trip.days.length === 0`，统一提示「该会话尚未生成行程」；
  - loading 态骨架改为时间线 / 中性骨架（不再渲染对话气泡骨架）；
  - 移除不再使用的 `GenerationFailureBubble` 导入；
  - 「返回会话」链接与行程时间线保留。
- 注释对齐（避免后人误读 D3/D6 回放标签）：
  - `frontend/src/app/conversations/[id]/page.tsx:11`「只读回放（D6）」→「只读行程视图」；
  - `frontend/src/components/layout/conversation-list-item.tsx:130`「只读回放态」→「只读行程视图态」；
  - `conversation-detail.tsx` 顶部「只读回放(D3)/对话回放」注释同步更新。
- `frontend/src/__tests__/components/conversation-detail.test.tsx`：
  - 删除「renders the message history in order…」（第 36 行）与「renders GENERATION_FAILED messages…」（第 62 行）两条用例；
  - 保留「does not trigger any LLM / trip-generation call」「shows an error state when the fetch fails」「renders the structured trip timeline」；
  - 新增：「标题由关联行程派生（断言『{城市} {N} 日游』）」「无关联行程时显示『该会话尚未生成行程』」「关联行程但 days 为空时同样显示该提示」。
- `openspec/specs/conversation-flow-ui/spec.md`、`openspec/specs/conversation-list-ui/spec.md`（含 Purpose）、`openspec/specs/conversation-session/spec.md`：按上述 Modified Capabilities 的 requirement + scenario 级 delta 更新（delta 形式）。
- 后端零改动。
