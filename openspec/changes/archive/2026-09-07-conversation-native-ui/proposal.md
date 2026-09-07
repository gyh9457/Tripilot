## Why

后端「对话原生」数据模型已就位（`trip-status-2state` 已合入 main）：行程状态收敛为 2 值 `PLANNING`/`GENERATED`、创建必须携带必填 `conversation_id`、生成失败写入 `type=GENERATION_FAILED` 会话消息、状态流终态为 `GENERATED`。但前端仍停留在旧模型，使「对话为唯一骨架」范式在客户端断裂：

- 生成完成后 `conversation-input.tsx:182` 直接 `router.push('/trips/{id}')`，**遗弃会话**——用户跳离对话、丢失续聊上下文，与「生成完留在会话看内嵌方案」决策冲突（P0②）。
- 前端 `Trip` 类型**缺 `conversation_id`** 字段，`CreateTripRequest.conversation_id` 仍是可选 `?`；后端已改为必填并返回 400，前端传 `undefined` 将使创建失败（P0③）。
- 前端 `Trip.status` 仍是松散 `string`，未对齐 `PLANNING`/`GENERATED`；SSE 终态判定仍可能按旧值，状态分组与详情徽标无法正确呈现（蓝图 §7.3#4）。
- `/conversations/[id]` 是自绘**只读**消息列表、无输入框、不触发 LLM——历史会话无法续聊，是最大体验断点（P0①）。
- 后端已能写入 `GENERATION_FAILED` 消息，但前端**无任何渲染逻辑**，失败在客户端不可见、无行内重试入口（页 11 对话式失败气泡缺失）。

本变更把后端已落地的 2 态 + 必填会话红利在客户端兑现，使对话成为唯一骨架、结构化行程为真相源。

## What Changes

- **历史会话可续聊（P0①）**：`/conversations/[id]` 由只读消息列表改为可输入对话视图；挂载时复用指定 `conversation_id`，复用既有 `requirement-adapter` 规划/生成编排（解析 → 确认 → 创建行程 → 后台生成），使旧会话能继续与 AI 对话修改。
- **生成完留在会话（P0②）**：`conversation-input.tsx` 创建行程成功后**不再 `router.push` 跳走**；留在当前对话视图，订阅该行程状态流（SSE），在对话流内联呈现生成进度与按天自然语言方案（页 4/5），以「查看行程 →」作为回程 CTA 而非强制跳转。
- **前端类型与状态模型对齐（P0③）**：`Trip` 补 `conversation_id`（必填）；`CreateTripRequest.conversation_id` 由可选改为**必填**；`Trip.status` 由 `string` 收敛为联合类型 `'PLANNING' | 'GENERATED'`；SSE 终态判定改判 `GENERATED`；`deleted_at` 透传（软删过滤由后端承担，前端据响应渲染）。
- **对话式失败呈现（页 11）**：会话消息流渲染 `type=GENERATION_FAILED` 的消息为**助手失败消息（浅红气泡 `#FBECEC`/`#D64545`）**并保留需求摘要；气泡内提供**单个行内「重试生成」文本按钮**（铁律 3 唯一例外），点击后重新触发行程生成；顶部 chip「生成失败」；对话流内失败沿用对话骨架，不用独立错误卡。
- **行程卡片导航分发（§2.1）**：「我的行程」卡片按状态分发——未完成（`PLANNING`）跳对应会话可续聊；已完成（`GENERATED`）跳原会话只读。

## Capabilities

### New Capabilities

（无新增能力；本变更是对既有前端对话体验的改造，承接后端已落地的会话/生成模型。）

### Modified Capabilities

- `conversation-session`：前端会话视图由只读改为**可输入续聊**（挂载指定 `conversation_id` 并触发规划编排）；新增「渲染 `GENERATION_FAILED` 失败消息为对话式浅红气泡 + 行内重试」的消费侧行为，承接 `conversation-session`「会话消息类型字段」已登记的 `GENERATION_FAILED` 枚举。
- `trip-generation`：前端创建行程请求**必须携带 `conversation_id`**（与后端必填一致）；行程状态模型对齐 `PLANNING`/`GENERATED`；订阅状态流的终态判定改 `GENERATED`；「我的行程」按状态将卡片导航至会话（续聊/只读）。

## 非目标（仅真实边界歧义）

- **成品行程的「编辑 = 继续原会话」「重新规划 = 新会话 + 新 Trip」出口不在本变更**：本变更仅落地「卡片按状态跳会话」导航（GENERATED→只读、PLANNING→续聊）。该出口语义与蓝图 §2.1「已完成→只读」存在冲突，留独立 change 统一，详见待决 #3。

## Impact

- 前端组件层：`conversation-input.tsx`（移除跳转、接入 SSE 内联方案）、`conversations/[id]/page.tsx`（只读 → 可输入，复用 adapter）、「我的行程」卡片（状态分发导航）、会话消息渲染组件（新增 `GENERATION_FAILED` 气泡）。
- 前端类型层：`types/index.ts` 的 `Trip`（补 `conversation_id`、收紧 `status`）、`CreateTripRequest`（`conversation_id` 必填）、消息类型（含 `type` 字段）。
- 前端数据层：`lib/api` 行程创建传必填 `conversation_id`；新增/复用状态流订阅（SSE）与失败重试触发。
- 规范层：`conversation-session` / `trip-generation` 能力文档补充前端消费侧行为。

## 设计决议（proposal 阶段 4 项待决已全部决议，已 review 确认）

1. **两个对话视图合一（已决议）**：统一为同一 `ConversationInput` 组件，按是否传入 `conversationId` 切换「新建 / 续聊」双模式。`/conversations/[id]/page.tsx` 退化为薄包装——挂载 `ConversationInput` 并锁定该 `conversation_id`（不再自建只读消息列表）；`/` 不传 id，挂载时复用/新建空会话（沿用现有 `PENDING_CONVERSATION_KEY` 逻辑）。即"合一"方案：单组件、双模式。
2. **续聊如何触发 LLM（已决议：复用 `requirement-adapter`，不新增后端端点）**：后端 `conversation-session`「向会话追加消息（纯记录）」明确**不触发 LLM**。续聊若要继续规划，前端直接复用既有 `requirement-adapter` 规划编排（解析/确认/创建行程/触发生成），仅把 `conversationId` 锁定到已有会话——不改后端 `append` 语义、不为「续聊」单独开端点。`POST /trips` 已接受必填 `conversation_id` 且 1:1 唯一，前端复用 adapter 即可闭环，后端无需改动。
3. **「编辑」vs「只读」冲突（已决议：本 change 先按蓝图 §2.1「已完成 → 只读」落地导航，编辑/重新规划留独立 change）**：记忆中 2026-09-04 拍板「GENERATED 行程：编辑 = 继续原会话、重新规划 = 新会话 + 新 Trip」，与蓝图 §2.1「已完成 → 跳原会话只读、不提供 AI 入口」相反。本变更仅落地「卡片按状态跳会话」导航：GENERATED 卡片跳原会话**只读**（无输入框、无 AI 入口），PLANNING 卡片跳会话**续聊**（可输入）。「编辑 = 继续原会话」「重新规划 = 新会话 + 新 Trip」两出口语义留独立 change 统一，不在本变更。
4. **SSE 订阅挂载点（已决议：挂在 `ConversationInput` 组件内）**：生成进度（页 4）/内联方案（页 5）在单一对话组件生命周期内渲染——创建行程成功后订阅该 trip 的 `/trips/{id}/stream`，续聊模式下若会话末条为 `GENERATION_FAILED` 也在此挂载渲染失败气泡 + 行内重试。状态流订阅与 `ConversationInput` 组件生命周期耦合，组件卸载时清理订阅，不另起独立订阅层。
