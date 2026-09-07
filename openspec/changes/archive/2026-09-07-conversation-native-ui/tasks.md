## 1. 后端：行程创建 upsert 语义（D1）

- [ ] 将 `create_trip` use case 改为 **ensure-trip-for-conversation**：同 `conversation_id` 已存在 trip 时，原地保留 `trip_id`、`status` 重置 `PLANNING`、按请求覆盖或保留 `requirements`、清除该 trip 所属会话的旧 `GENERATION_FAILED` 消息、重新 `enqueue` 生成任务；不存在时走原创建逻辑
- [ ] `POST /trips` 路由与 `CreateTripRequest` 契约不变（仍必填 `conversation_id`），返回 upsert 后的 trip（新建 201 / 已存在 200，结构同 `TripOut`）
- [ ] 后端单测覆盖：已存在 trip 重跑、不存在 trip 新建、重试不携需求保留原值、清旧失败消息

## 2. 前端类型与状态模型对齐（D3）

- [ ] `types/index.ts` 的 `Trip` 新增 `conversation_id: string`（必填），`status` 由 `string` 收敛为联合 `'PLANNING' | 'GENERATED'`，透传 `deleted_at`
- [ ] `CreateTripRequest.conversation_id` 由可选 `?` 改为必填
- [ ] 会话消息类型补 `type?: 'GENERATION_FAILED' | null`
- [ ] `lib/api` 行程创建请求体携带必填 `conversation_id`；缺失时在发出前拦截（不调 `POST /trips`）

## 3. 对话视图合一（D2）

- [ ] `ConversationInput` 新增 `conversationId?` prop 双模式：不传 = 新建（沿用 `PENDING_CONVERSATION_KEY`）；传入 = 续聊（锁定 id、复用 `requirement-adapter`）
- [ ] `/conversations/[id]/page.tsx` 退化为薄包装：解析路由参数挂载 `<ConversationInput conversationId={id} />`，删除原只读消息列表

## 4. 生成完留在会话 + SSE 内联（G1/D5）

- [ ] `conversation-input.tsx` 创建成功后移除 `router.push('/trips/{id}')`（L182），留在当前对话视图
- [ ] 修正 L129 `conversation_id: conversationIdRef.current ?? undefined` → 续聊模式传真实 id（不再 `?? undefined` 触发后端 400）
- [ ] 创建/重跑成功后订阅该 trip 的 `/trips/{id}/stream`：终态 `GENERATED` 停订并内联渲染按天方案（页 5），`PLANNING` 期间保持连接
- [ ] 内联渲染生成进度（页 4）；组件卸载时清理订阅（关闭连接 / 取消订阅）

## 5. 对话式失败呈现（D4）

- [ ] 消息渲染组件识别 `type=GENERATION_FAILED`：浅红气泡（`#FBECEC` 底 / `#D64545` 字）+ 顶部 chip「生成失败」+ 保留需求摘要
- [ ] 气泡内单个行内「重试生成」文本按钮：点击复用 `POST /trips`（upsert、不携新需求）重触发并订阅状态流
- [ ] 续聊模式下会话末条为 `GENERATION_FAILED` 时同样挂载渲染失败气泡 + 行内重试（并入 D5 订阅）

## 6. 卡片按状态导航 + 只读派生（D6/G5）

- [ ] `ConversationInput` 新增 `readOnly?` prop：`true` 时隐藏 composer、不提供 AI 入口，仅渲染历史消息与方案链接
- [ ] 「我的行程」卡片按 `status` 分发：PLANNING → `<ConversationInput conversationId readOnly={false}>`，GENERATED → `<ConversationInput conversationId readOnly />`

## 7. 测试

- [ ] 后端：upsert use case 单测（含组 1 的覆盖点）
- [ ] 前端：`ConversationInput` 双模式渲染、续聊锁定 id、失败气泡 + 行内重试、SSE 终态停订、卡片导航分发的单测 / 集成测

## 8. 文档与收尾

- [ ] 更新 `mine/功能蓝图重设计.md` §2.1 / §7，标注本 change 已落地 P0①②③ 与页 11 对话式失败
- [ ] （本 change 全部 review 通过后，由 `openspec archive conversation-native-ui --yes` 单独执行归档，不计入实现 commit）
