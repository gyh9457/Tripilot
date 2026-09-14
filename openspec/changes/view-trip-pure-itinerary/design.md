# view-trip-pure-itinerary Design

## Context

已核实的前端现状（`frontend/src`，2026-09-14）：

- 「查看行程」入口在 `conversation-header.tsx:34-41`：仅 `generated` 态渲染 `查看行程 →`，跳 `/conversations/[id]?readonly=1`。
- 路由 `app/conversations/[id]/page.tsx` 把 `readOnly` 透传给 `ConversationInput`；`conversation-input.tsx:78-83` 在 `readOnly` 时提前返回 `<ConversationDetail id={id} />`，不挂载 assistant-ui runtime。
- `conversation-detail.tsx`（148 行）当前渲染三块：① 首条用户消息截断或「对话回放」作 h1 标题；② 全部 `data.messages` 气泡（含 `GENERATION_FAILED` 专用气泡）；③ 关联 trip 时的「行程方案」h2 + `DayTimeline`。加载态是一排气泡骨架。
- 取数现状：`api.conversations.get(id)` 拿到 `ConversationDetailData`（`trip_id` + `messages`），再 `api.trips.get(d.trip_id)` 拿结构化 trip；`messages` 仅用于气泡与标题。
- 标题派生函数 `deriveConversationTitle(trip, fallback?)`（`flow-state.ts:60-66`）：`trip` 为空 → `fallback` 截断或「新对话」；有 `trip` → `{city} {days} 日游`（days>0）或 `{city} 行程`（days=0）。续聊头部已用此函数，标题口径同源。
- 后端约束（来自既有契约）：无「按会话直接取 trip」的端点，`conversations.get` 是唯一能拿到 `trip_id` 的入口；本变更后端零改动（见 Non-Goals）。
- 待清理的陈旧注释：`page.tsx:11`「只读回放（D6）」、`conversation-list-item.tsx:130`「只读回放态」、`conversation-detail.tsx:12-13`「只读回放(D3)/对话回放」、`conversation-input.tsx:66` props 注释「仅回放历史…（D6）」。

## Goals

- 「查看行程」落点收敛为纯行程视图：仅呈现关联行程时间线与行程标题，无消息气泡、无输入区。
- 标题、空态、加载态与「纯行程」语义自洽，不再出现对话气泡残影。
- 删除 D6 对话回放能力的消息渲染部分，YAGNI；续聊态已完整承接对话历史与微调。
- 注释与 spec 同步，避免后人误读 D3/D6 回放标签。

## Non-Goals

- 不改动后端：不新增「按会话取 trip」端点、不改动 `conversations.get` / `trips.get` 响应结构。
- 不改动 `DayTimeline`、`PlanDaySection`、续聊态（`ConversationThread`）的任何形态。
- 不改动「查看行程」入口位置、链接地址、侧边栏选中态（含只读态点当前会话返回续聊的特殊处理，该逻辑在 `conversation-list-item.tsx:128-136` 保留不动，仅改注释措辞）。
- 不为只读视图新增输入能力或微调入口。

## Decisions

### D1：数据获取保留 `conversations.get` 仅取 `trip_id`，移除 `messages` 消费

**问题**：纯行程视图不再需要 `messages`，但取 trip 必须先拿到 `trip_id`；后端无「按会话直接取 trip」端点，且本变更后端零改动。

**结论**：保留 `api.conversations.get(id)` 仅用于取得 `trip_id`，随后 `api.trips.get(trip_id)` 取结构化行程；完全停止读取 `data.messages`（标题改由 `trip` 派生，见 D2）。`ConversationDetailData` 类型仍可复用，仅不再访问其 `messages` 字段。

**备选**：① 新增 `trips.getByConversation(id)` 端点 —— 否决，违反后端零改动；② 把 `trip_id` 写进路由参数（`/conversations/[id]/trip/[tid]?readonly=1`）绕过 `conversations.get` —— 否决，改动入口与侧边栏链接、`conversation-list-item` 选中态，外溢大；只读视图本就由会话进入，经 `trip_id` 二次取数是既成结构。

**取舍**：`conversations.get` 仍会返回 `messages` 字段（带宽浪费），但只读视图不解析它；该浪费与「对话历史已存于会话、可被续聊态回看」的定位一致，不值得为省带宽改后端。

### D2：标题由 `trip` 经 `deriveConversationTitle` 派生，移除首条消息截断逻辑

**结论**：删除 `data.messages.find(m => m.role === 'user')` 的截断标题逻辑与「对话回放」兜底文案；h1 标题改为 `deriveConversationTitle(trip)`（与续聊头部同源，均为 `{city} {N} 日游`）。空态（见 D3）不渲染 h1。

**取舍**：零 days 的 `trip`（PLANNING 态）经 `deriveConversationTitle` 会返回「{city} 行程」，但空态分支（D3）统一走提示文案、不渲染 h1，故「{city} 行程」不会作为空态页标题出现，避免语义错位。

### D3：空态判定统一为 `!trip || trip.days.length === 0`

**结论**：会话未关联 trip，或关联 trip 但 `days` 为空（含 PLANNING 态尚未产出天）时，统一渲染居中提示「该会话尚未生成行程」，不渲染 h1 标题、不渲染「行程方案」h2、不渲染 `DayTimeline`；保留「← 返回会话」链接（指向续聊态，使对话历史可在此回看/微调）。

**取舍**：原代码以 `data.messages.length === 0` 判「暂无消息」——该分支随消息渲染一并移除；空态语义从「无消息」改为「无行程内容」，与纯行程视图定位一致。

### D4：加载骨架由对话气泡改为时间线 / 中性骨架

**问题**：当前 loading 返回一排气泡骨架（`Skeleton` 行 + 右对齐行），纯行程视图加载时仍出现对话气泡残影，与落点语义割裂。

**结论**：loading 态改为 2–3 个整宽 `h-24 w-full` 的 `Skeleton` 块（模拟 `DayTimeline` 的日卡片形态），保留外层 `py-24` 容器；不再渲染右对齐气泡行。

**取舍**：骨架只表达「行程卡片在加载」，不模拟气泡，避免误导用户以为只读视图有对话。

### D5：「行程方案」h2 保留为区块标签

**结论**：`trip && trip.days.length > 0` 时，h1（`deriveConversationTitle`）下方保留「行程方案」h2，其后渲染各 `DayTimeline`。h1 为行程标题、h2 为区块分区标签，二者语义不冲突，不删除 h2。

### D6：移除消息气泡与 `GenerationFailureBubble` 渲染

**结论**：删除 `data.messages.map(...)` 的消息气泡渲染、`GENERATION_FAILED` 专用气泡分支，以及 `GenerationFailureBubble` 导入。只读视图只承载行程时间线；失败消息的回看由续聊态（`FailureAwareAssistantMessage`）承接，不在只读视图消费。

### D7：行程拉取失败提示「加载行程失败」

**问题**：原 `api.trips.get` 失败时静默（仅不展示时间线），在纯行程视图下会变成空白页，无反馈。

**结论**：新增 `tripError` 状态；`api.trips.get` 的 `.catch` 置 `tripError = '加载行程失败'`，渲染该居中提示（保留「← 返回会话」）。与 `conversations.get` 失败的「加载会话失败」区分两层错误：`data` 取回失败 → 「加载会话失败」；`data` 成功但 trip 取回失败 → 「加载行程失败」。

### D8：注释对齐，清除 D3/D6 回放标签

**结论**：四处注释同步更新，使后人不再误读为「对话回放」：

| 位置 | 原措辞 | 改为 |
|---|---|---|
| `app/conversations/[id]/page.tsx:11` | `?readonly=1` 时为只读回放（D6） | 只读行程视图（仅呈现行程内容） |
| `conversation-list-item.tsx:130` | 只读回放态（?readonly=1） | 只读行程视图态（?readonly=1）；行为（点当前会话返回续聊）不变 |
| `conversation-detail.tsx:12-13` 顶部注释 | 只读回放(D3)/对话回放 | 只读行程视图（仅呈现行程内容，不渲染对话历史） |
| `conversation-input.tsx:66` props 注释 | 仅回放历史，不提供输入入口（D6） | 只读行程视图，仅呈现行程内容，不提供输入入口 |

`conversation-list-item.tsx:128-136` 的「例外：只读态下点击放行返回续聊」逻辑**保留不改**，仅第 130 行注释标签由「回放态」改「行程视图态」。

## Risks / Trade-offs

- **`conversations.get` 冗余 payload（D1）**：只读视图拉回的 `messages` 不再使用，带宽浪费。缓解：不值得为省带宽改后端；对话历史由续聊态承接，只读视图职责收窄为「只呈现行程」，语义清晰。
- **空态文案与标题的边界（D2/D3）**：零 days 的 `trip` 不会被渲染为「{city} 行程」标题，统一走空态提示。缓解：D3 在渲染 h1 前先判 `days.length > 0`，空态永远不进标题分支。
- **双层错误（D7）**：`conversations.get` 与 `trips.get` 各有一类失败文案，需测试分别覆盖。缓解：测试断言「会话取回失败→加载会话失败」「trip 取回失败→加载行程失败」两条路径。
- **测试对齐**：`conversation-detail.test.tsx` 需删「渲染消息历史」「渲染 GENERATION_FAILED」两条用例，新增「标题由 trip 派生」「无关联 trip 显示该会话尚未生成行程」「关联 trip 但 days 为空同提示」用例；其余「不触发 LLM/生成调用」「fetch 失败错误态」「渲染结构化时间线」保留。具体见 `tasks.md`。
