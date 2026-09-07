## Context

后端数据模型已由 `trip-status-2state` 落定（已合入 main）：行程状态 2 态 `PLANNING`/`GENERATED`、创建必携必填 `conversation_id`、生成失败写入 `type=GENERATION_FAILED` 会话消息、状态流终态为 `GENERATED`。本变更把这套模型在前端兑现，使「对话为唯一骨架」范式在客户端闭环。

前端现状（已核实）：
- `frontend/src/components/trips/conversation-input.tsx`：L129 `conversation_id: conversationIdRef.current ?? undefined`（续聊锁真实 id 会与后端唯一约束冲突）；L182 `router.push('/trips/{id}')` 生成完跳离会话（遗弃上下文）；L176–188 用 `createdTrip` 渲染跳转卡片。
- `frontend/src/types/index.ts`：L44–51 `Trip` 无 `conversation_id`、`status: string` 松散；L57 `CreateTripRequest.conversation_id?` 可选（后端已改必填，前端传 `undefined` 会 400）。
- `frontend/src/app/conversations/[id]/page.tsx`：自绘只读消息列表、无输入框、不触发 LLM。
- `frontend/src/lib/assistant/requirement-adapter.ts`：仅做 parse/confirm，创建 trip 由组件层 `onConfirmRequested` 调 `POST /trips`。
- 后端 `POST /trips`（`presentation/routes/trips.py`）受 `conversation_id` 唯一约束（迁移 `b2c3d4e5f6a7`），**同一会话无法二次创建 trip**；且**无「按 trip 重新触发生成」端点**。

## Goals

- G1 生成完留在会话：创建成功后不 `router.push` 跳走，在对话流内联呈现生成进度（页 4）与按天方案（页 5），「查看行程 →」作回程 CTA。
- G2 历史会话可续聊：`/conversations/[id]` 由只读列表改为可输入对话视图，复用规划编排继续与 AI 对话修改。
- G3 对话式失败：渲染 `type=GENERATION_FAILED` 为浅红气泡 + 单个行内「重试生成」按钮，点击后重新触发生成。
- G4 前端类型/状态对齐：补 `conversation_id`、收敛 `status` 为两态联合、SSE 终态改 `GENERATED`。
- G5 卡片按状态导航：PLANNING→续聊视图、GENERATED→只读视图。

## Non-Goals

- 找回 / 修改密码（蓝图 B）不在本变更。
- 部署上线（蓝图 C）不在本变更。
- 「编辑 = 继续原会话」「重新规划 = 新会话 + 新 Trip」成品行程操作出口不在本变更（与 §2.1 冲突，留独立 change）。
- 后端领域模型 / 持久化 / 生成链路重构不在本变更（已由 `trip-status-2state` 完成）；仅本变更所需的**最小后端生成触发机制**在 D1 内界定。

## Decisions

### D1 重新触发生成的后端机制 → 方案 Y：`POST /trips` 语义升级为 upsert

**问题**：G2 续聊改行程（覆盖需求重新规划）与 G3 行内重试（按原需求重跑）都要求「对已有 trip 重新触发生成」。但现有 `POST /trips` 受 `conversation_id` 唯一约束，对同一会话第二次 `save` 会撞 `IntegrityError`；且后端无 regenerate 端点。proposal #2 原假设「复用 adapter、后端无需改动」在唯一约束下**不成立**，必须给后端一个触发路径。

**方案 Y（采用）**：将 `POST /trips` 的 `create_trip` use case 语义升级为 **ensure-trip-for-conversation（upsert）**：
- 若 `conversation_id` 对应的 trip 已存在：原地保留 `trip_id`，`status` 重置为 `PLANNING`，覆盖 `requirements`（请求携带时）或保留原值（请求未携带，用于纯重试），清除旧的失败消息，重新 `enqueue` 生成任务，返回该 `trip_id` 与 `PLANNING`。
- 若不存在：走原创建逻辑。

**为何选 Y 而非 Z/W**：
- Z（新增 `POST /trips/{id}/regenerate` 端点）语义最清晰，但违背 proposal #2「不新增端点」的明确决议，且前端需为「重试 / 续聊 / 新建」三处维护不同调用。
- W（本变更不做生成触发）直接放弃 G2/G3 的核心价值，否决。
- Y 不新增端点、贴合 #2 字面「不新增端点」，仅微调 `create_trip` 一处语义；前端续聊与重试统一复用 `POST /trips`，由 adapter 编排，无需感知「新建 / 重跑」差异。

**代价（已记入 Risks）**：`create_trip` 不再纯粹创建，需处理「已存在 trip」分支；续聊场景下历史 `requirements` 被新需求覆盖（符合续聊意图）。

### D2 对话视图合一 → 单 `ConversationInput` 双模式

将 `/` 与 `/conversations/[id]` 统一为同一 `ConversationInput` 组件，以 prop `conversationId?: string` 区分：
- 不传 → 「新建」模式：沿用现有 `PENDING_CONVERSATION_KEY` 逻辑（自建/复用空会话）。
- 传入 → 「续聊」模式：组件挂载即锁定该 `conversation_id`，渲染输入框并复用 `requirement-adapter`，不再自建只读列表。
- `/conversations/[id]/page.tsx` 退化为薄包装：仅解析路由参数并挂载 `<ConversationInput conversationId={id} />`。

### D3 前端类型与状态模型对齐

- `types/index.ts` 的 `Trip`：新增 `conversation_id: string`（必填，对齐后端）；`status` 由 `string` 收敛为联合 `'PLANNING' | 'GENERATED'`；透传 `deleted_at`（软删过滤由后端承担，前端据响应渲染）。
- `CreateTripRequest.conversation_id`：由可选 `?` 改为必填。
- 会话消息类型补 `type?: 'GENERATION_FAILED' | null`。
- `lib/api` 行程创建请求体携带必填 `conversation_id`；缺失时前端在发出前拦截（不调 `POST /trips`）。

### D4 对话式失败呈现

- 消息渲染组件识别 `type=GENERATION_FAILED`：渲染为助手失败消息浅红气泡（语义色 `#FBECEC` 底 / `#D64545` 字），保留需求摘要；顶部 chip 标「生成失败」。
- 气泡内提供**单个行内「重试生成」文本按钮**（遵守铁律：不堆交互控件）。点击 → 复用 `POST /trips`（D1 upsert，不携带新需求，保留原需求）重新触发并订阅状态流。
- 失败沿用对话骨架，不弹独立错误卡。

### D5 SSE 订阅挂载点 → `ConversationInput` 组件内

- 单一对话组件生命周期内：创建/重跑成功后订阅该 trip 的 `/trips/{id}/stream`。
- 终态 `GENERATED` → 停止订阅，内联渲染按天方案（页 5）；PLANNING 期间保持连接。
- 续聊模式下若会话末条为 `GENERATION_FAILED`，同样在此挂载渲染失败气泡 + 行内重试。
- 组件卸载时清理订阅（关闭 EventSource / 取消订阅），不另起独立订阅层。

### D6 只读派生 → `readOnly` prop

- `ConversationInput` 新增 `readOnly?: boolean`（由导航来源决定）：`readOnly=true` 时隐藏 composer、不提供 AI 入口，仅渲染历史消息与（只读的）方案链接。
- 导航分发（G5）：PLANNING 卡片 → `<ConversationInput conversationId={id} />`（可输入续聊）；GENERATED 卡片 → `<ConversationInput conversationId={id} readOnly />`（只读）。

## Risks · Trade-offs

- **R1（D1）upsert 微调 `create_trip` 语义**：`1:1` 约束下需处理「已存在 trip」分支，续聊会覆盖历史 `requirements`。缓解：续聊场景本就意图用新需求重规划；重试场景不携带需求、保留原值。并发重跑风险低（单用户单会话），暂不加锁。
- **R2（D2/D6）合一组件复杂度**：双模式 + `readOnly` 使 `ConversationInput` 责任增多。缓解：模式差异收敛为「是否锁 conversationId」「是否显示 composer」两个开关，不动核心编排。
- **R3（D4）失败消息依赖消息顺序**：行内重试假设「会话末条为 `GENERATION_FAILED`」才渲染重试。缓解：渲染层按 `type` 字段判定单条消息，不依赖末条位置；重试按钮绑定该消息所属 trip。
- **R4（D1）后端改动超出 proposal #2 字面**：proposal #2 写「后端无需改动」，design 实际要求 `create_trip` upsert 微调。此为对 #2 隐含错误假设的必要修正，未新增端点、范围可控；spec 的「重新触发生成」场景依赖此后端机制，已在 R1 标注。
