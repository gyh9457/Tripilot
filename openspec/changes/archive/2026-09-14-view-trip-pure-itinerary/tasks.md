## 1. 数据获取与标题/空态/错误收敛（D1、D2、D3、D7）

- [ ] 1.1 在 `frontend/src/components/conversations/conversation-detail.tsx` 中移除 `data.messages` 的一切消费：删除 `firstUser` 截断标题逻辑（现 80–85 行）、`messages.map` 气泡渲染（现 100–124 行）与「暂无消息」分支；保留 `api.conversations.get(id)` 仅用于取得 `trip_id`，再 `api.trips.get(d.trip_id)` 取结构化行程。验证：组件内不再访问 `data.messages` 任何字段（grep `data.messages` 无命中）。
- [ ] 1.2 标题改由 `deriveConversationTitle(trip)` 派生（从 `@/lib/assistant/flow-state` 导入，与续聊头部同源）；当 `!trip || trip.days.length === 0` 时**不渲染 h1 标题**（走空态分支）。验证：传入 `trip` 为东京 5 日 → h1 为「东京 5 日游」；`trip` 为 null → 无 h1、走提示。
- [ ] 1.3 空态（`!trip || trip.days.length === 0`）渲染居中提示「该会话尚未生成行程」，不渲染「行程方案」h2 与 `DayTimeline`；保留「← 返回会话」链接（指向续聊态）。验证：未关联 trip 的会话、关联 trip 但 `days` 为空的 PLANNING 态会话，均只显示该提示 + 返回链接。
- [ ] 1.4 新增 `tripError` 状态：`api.trips.get` 的 `.catch` 置 `tripError = '加载行程失败'`，渲染该居中提示（保留「← 返回会话」）。与 `conversations.get` 失败的「加载会话失败」分层（`data` 取回失败 → 加载会话失败；`data` 成功但 trip 取回失败 → 加载行程失败）。验证：mock `trips.get` 拒绝 → 文案「加载行程失败」；mock `conversations.get` 拒绝 → 文案「加载会话失败」。

## 2. 渲染层收敛（D4、D5、D6）

- [ ] 2.1 删除 `data.messages` 气泡渲染与 `GENERATION_FAILED` 专用气泡分支，删除 `GenerationFailureBubble` 导入（现第 10 行）；只读视图只承载行程时间线，失败消息回看由续聊态承接。验证：组件内无 `GenerationFailureBubble` 引用、无消息气泡 JSX。
- [ ] 2.2 加载态（`loading` 分支，现 56–67 行）由对话气泡骨架改为 2–3 个整宽块（`Skeleton className="h-24 w-full"`）模拟 `DayTimeline` 日卡片，保留外层 `py-24` 容器，不再渲染右对齐气泡行。验证：loading 时不出现气泡状骨架。
- [ ] 2.3 当 `trip && trip.days.length > 0` 时：h1（`deriveConversationTitle`）下方保留「行程方案」h2（区块标签），其后渲染各 `DayTimeline`；移除原「暂无消息」分支（已随消息移除）。验证：有行程时 h1 + 行程方案 h2 + 时间线三部分齐全。

## 3. 注释对齐（D8）

- [ ] 3.1 `frontend/src/app/conversations/[id]/page.tsx:11` 注释「`?readonly=1` 时为只读回放（D6）」改为「只读行程视图（仅呈现行程内容）」。
- [ ] 3.2 `frontend/src/components/layout/conversation-list-item.tsx:130` 注释「只读回放态（?readonly=1）」改为「只读行程视图态（?readonly=1）」；其下「点当前会话返回续聊」的**行为逻辑（128–136 行）保留不动**。验证：注释词更新，侧边栏选中态与只读态点当前会话返回续聊的行为不变。
- [ ] 3.3 `frontend/src/components/conversations/conversation-detail.tsx:12-13` 顶部注释「只读回放(D3)/对话回放」改为「只读行程视图（仅呈现行程内容，不渲染对话历史）」，并同步更新 28–29 行的「二次拉取结构化 days」注释措辞。
- [ ] 3.4 `frontend/src/components/trips/conversation-input.tsx:66` props 注释「仅回放历史，不提供输入入口（D6）」改为「只读行程视图，仅呈现行程内容，不提供输入入口」。验证：`grep -rn "只读回放\|对话回放" frontend/src` 无命中。

## 4. 测试与校验

- [ ] 4.1 改 `frontend/src/__tests__/components/conversation-detail.test.tsx`：删除「renders the message history in order…」（现第 36 行起）与「renders GENERATION_FAILED messages…」（现第 62 行起）两条用例；保留「does not trigger any LLM / trip-generation call」「shows an error state when the fetch fails」「renders the structured trip timeline」。
- [ ] 4.2 同文件新增三条用例：① 标题由关联 trip 派生（断言「{城市} {N} 日游」）；② 无关联 trip 时显示「该会话尚未生成行程」；③ 关联 trip 但 `days` 为空时同样显示该提示。验证：`npx vitest run src/__tests__/components/conversation-detail.test.tsx` 通过。
- [ ] 4.3 跑 `npx tsc --noEmit` 确认无类型错误（既有 `jsdom-bootstrap.ts` 缺 `@types/jsdom` 的预存问题不在本次范围）。验证：exit 0（仅预存告警可忽略）。
- [ ] 4.4 本地冒烟：已生成行程会话 → 点「查看行程」→ 只读视图仅行程标题 + 时间线、无消息气泡、可「返回会话」；未生成行程会话走只读 → 显示「该会话尚未生成行程」。验证：手动走通两态。

<!-- 归档（openspec archive）属变更收尾/生命周期动作，不在实现任务内：按项目收尾四步（分类提交 → openspec validate → archive --yes → merge）在代码落地并 review 后执行。 -->
