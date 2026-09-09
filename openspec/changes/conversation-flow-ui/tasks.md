## 1. 状态派生与会话头部（D1、D7、D8）

- [ ] 1.1 在 `frontend/src/components/trips/conversation-input.tsx` 抽出纯函数 `deriveFlowState({ hasMessages, trip, hasFailure, generating })`，返回 `'empty' | 'clarifying' | 'generating' | 'failed' | 'generated'`，作为唯一状态来源；组件内不再散落布尔判断。验证：对 5 组入参分别调用，返回值与上表一致。
- [ ] 1.2 新建 `frontend/src/components/trips/conversation-header.tsx`：标题与状态标识同行，标题 20/Bold/`text-foreground`；空态不渲染本组件（由 1.3 的空态分支保证）。验证：传入 `title` 后呈现对应文字。
- [ ] 1.3 标题派生：无关联行程 → 「新对话」；已关联行程 → `{destination.city} {N} 日游`（N 由 `date_range` 计算，同一工具函数复用 `lib/utils.ts` 既有日期工具）。验证：无行程时渲染「新对话」，东京 5 天行程渲染「东京 5 日游」。
- [ ] 1.4 「查看行程」入口：仅在 `generated` 态渲染，主色填充、圆角 10、文字 14/Medium/白色，链接指向 `/conversations/{conversation_id}?readonly=1`（既有只读视图，不新建路由）。验证：`generating` / `failed` 态下该入口不存在；`generated` 态下 href 指向只读会话地址。
- [ ] 1.5 在 `conversation-input.tsx` 中按 `deriveFlowState` 挂载/卸载会话头部，并把既有 `ConversationWelcome` 限定在 `empty` 态。验证：空态无头部、有消息后头部出现。

## 2. 空态引导与目的地快捷入口（D4）

- [ ] 2.1 改造 `ConversationWelcome`：居中纵向排布——品牌头像（64×64、圆角 32、`bg-primary-soft`、内含 Inter Bold 24 主色首字「T」）、主标题 28/Bold/`text-foreground`「今天想去哪儿？」、副标题 15/Regular/`text-muted-foreground`「告诉我目的地、天数、偏好，我来帮你规划行程」。验证：三者自上而下居中呈现，字号与颜色取自令牌。
- [ ] 2.2 把 `SCENARIO_SUGGESTIONS` 替换为目的地 chip：东京 / 京都 / 大阪 / 北海道，chip 高 32、圆角 16、`bg-secondary` + `border-border`、文字 14/`#39404A`。验证：渲染出 4 个目的地 chip，无「亲子出游」等旧文案残留。
- [ ] 2.3 chip 点击直接发送对应示例提示词（`ThreadPrimitive.Suggestion` 带 `send`，不写入输入框等待二次确认）。示例提示词只保证目的地，不含天数与偏好。验证：点击「东京」后产生一条用户消息并触发解析。
- [ ] 2.4 删除旧建议条的测试引用与文案断言。验证：`npx vitest run src/__tests__/components/conversation-input.test.tsx` 通过。

## 3. 需求澄清与需求总结回显（D3）

- [ ] 3.1 `frontend/src/lib/assistant/requirement-adapter.ts` 的 `buildAssistantMessage` 缺失项分支改为输出 Markdown 有序列表：逐项列出天数、人数、偏好类型、预算（画布文案为「1. 打算去几天？2. 几个人一起？3. 有没有特别喜欢的类型（美食 / 文化 / 自然）？4. 预算大概多少？」）。验证：缺失目的地与日期时输出的文本含编号条目。
- [ ] 3.2 确认助手气泡沿用既有 Markdown 渲染，编号条目在气泡内呈现为有序列表，不引入表单控件。验证：气泡内渲染出 `<ol>` 结构，无 input/select。
- [ ] 3.3 信息齐全时输出需求总结：覆盖目的地、日期、天数、人数、偏好与预算，末尾提示可确认或调整（沿用现有 `summarizeRequirement`，补齐「人数」缺省时的表述）。验证：完整需求下助手消息同时含目的地、日期区间、天数、人数、偏好、预算。
- [ ] 3.4 明确不引入独立确认页与确认按钮：确认仍走既有的自然语言确认路径（`action=confirm` → `onConfirmRequested`）。验证：需求齐全后界面无「确认」按钮元素。

## 4. 生成进度（D2）

- [ ] 4.1 新建 `frontend/src/components/trips/generation-progress-card.tsx`：白底 + `border-border`、圆角 12、宽 520；标题 15/Medium/`text-foreground`「正在为你规划{destination} {N} 日行程…」。
- [ ] 4.2 阶段清单四步（解析需求 / 规划每日行程 / 推荐酒店与餐厅 / 生成完整方案），每步 14：已完成前缀「✓」+ `text-muted-foreground`，进行中前缀「●」+ 主色 Bold，待办前缀「○」+ `text-muted-foreground`。验证：三态文字颜色与字重两两不同。
- [ ] 4.3 进度推进：挂载后每 3 秒推进一阶段，进度条底 472×6 圆角 3 `bg-secondary`、填充主色按阶段百分比（50% / 75% …，画布 236/472 为瞬时快照）；收到终态立即置 100%。验证：快进 12 秒后为第三阶段，终态到达后填充宽度为 100%。
- [ ] 4.4 超时保护：超过 12 秒未终态则停在最后一阶段的进行中态，不再前进。验证：定时器推进到第四阶段后不再变化。
- [ ] 4.5 卡片底部说明 12/Regular/`text-muted-foreground`「可以离开页面，完成后在行程列表中可见」；界面不显示数字百分比。验证：文案存在且无 `%` 数字。
- [ ] 4.6 把生成卡片挂到助手消息位（替换现有「正在生成你的行程…」单行），并在重新生成时清除上一版方案（`setGeneratedPlan(null)` + 重置阶段）。验证：重跑时旧方案消失、阶段回到第一步。
- [ ] 4.7 挂载时按行程当前状态恢复呈现：进入会话时若行程仍为 `PLANNING` 且无失败消息，则呈现生成中并续订状态流（`streamTripStatus`），不得呈现空白。验证：以 `PLANNING` 行程重新挂载，生成卡片出现且状态流被订阅。

## 5. 生成结果内联呈现（D5、D9、D10）

- [ ] 5.1 新建 `frontend/src/components/trips/plan-day-section.tsx`：每日段落 = 标题 18/Medium/主色「Day {n} · {title}」+ 图片位 + 正文 14/行高 22/`text-foreground`（宽 720）+ 段间分隔线。验证：传入一个 day 渲染出标题、图片位与正文。
- [ ] 5.2 图片位为静态占位：360×120、圆角 12、`bg-secondary`、居中「图片」13/`text-muted-foreground`；不接图源、不发请求。验证：渲染无 `<img>` 且无网络请求。
- [ ] 5.3 生成完成后先渲染助手引导语（15/Medium/`text-foreground`，如「好的，{destination} {N} 日行程已经生成好了：」），再逐日渲染 `PlanDaySection`。验证：消息序列中引导语位于首段之前。
- [ ] 5.4 布局：容器纵向 flex，会话区占满剩余高度并内部滚动，composer 固定在其下方不被顶开；会话区底部叠一层 80 高的 `#F7F9FC` 透明→不透明渐变遮罩。验证：方案超长时仍可见 composer，且 composer 位置不变。
- [ ] 5.5 不改动 `frontend/src/components/trips/day-timeline.tsx` 与其既有测试（只读行程视图继续沿用）。验证：`npx vitest run src/__tests__/components/conversation-detail.test.tsx` 通过。

## 6. 生成失败回落（D8）

- [ ] 6.1 新建 `frontend/src/components/trips/generation-status-chip.tsx`：三态共用 chip（高 28、圆角 14、文字 12/Medium）——生成中 `bg-primary-soft` + 主色 + 8×8 主色脉冲点；已生成 `bg-primary-soft` + 主色 + 无脉冲点；生成失败 `bg-destructive-soft` + `#D64545` + 无脉冲点。验证：三态底色、文字色、脉冲点组合互不相同。
- [ ] 6.2 失败判定：会话内存在 `GENERATION_FAILED` 消息且当前无进行中的生成任务 → `failed`，由 `deriveFlowState` 统一产出。验证：失败消息存在时状态为 `failed` 而非 `generating`。
- [ ] 6.3 失败时退出生成态（清空 `activeGeneration`）：生成卡片不再呈现、状态标识切换为「生成失败」、composer 恢复默认占位并可输入；失败以对话内助手消息呈现，行内「重试生成」沿用既有 `FailureAwareAssistantMessage`。验证：失败后输入框可输入、生成卡片消失、chip 显示「生成失败」，且存在重试入口。
- [ ] 6.4 不新增独立错误卡片或整页错误视图。验证：失败态下无新增的居中错误卡容器。

## 7. 微调变更回显（D6、D1）

- [ ] 7.1 触发生成前把当前 `trip.days` 存入 ref 作为上一版快照；生成完成后按 `name + start_time` 比对得出新增/变化条目集合。验证：构造前后两版 days，比对结果只含新增与时间变化的条目。
- [ ] 7.2 `PlanDaySection` 支持 `highlightNames` 属性：命中条目渲染为 13/Bold/主色并追加「（新增）」，其余 13/Regular/`text-foreground`。验证：传入高亮集合后仅目标条目加粗并带标注。
- [ ] 7.3 微调回显：助手消息给出变更引导语，随后渲染变更后的日卡片（宽 520、白底 + `border-border`、圆角 12），末尾附一句变更说明 12/`text-muted-foreground`。验证：微调一轮后消息区出现引导语、日卡片与说明三段。
- [ ] 7.4 历史分隔标记：本轮微调与上文之间呈现 13/`text-muted-foreground` 的「··· 以上为之前的对话 ···」。验证：存在上一版快照时分隔标记出现，首次生成不出现。
- [ ] 7.5 微调期间与完成后 composer 保持可用（默认占位「说说你的想法，或让我继续优化…」）。验证：连续两轮微调无需刷新即可输入。

## 8. 输入区三态（D4、D2）

- [ ] 8.1 以 `Thread` 的 `components.Composer` 传入自定义 composer（**不修改** `src/components/assistant-ui/elements/` 下的 vendored 源码，避免被 `npx assistant-ui add` 覆盖）：容器 1136×64、圆角 32、白底 + `border-border`，生成中改为 `bg-secondary` 禁用态。验证：目录 `src/components/assistant-ui/` 无本次改动。
- [ ] 8.2 占位文案三态：空态「说说你想去哪，比如「东京 5 天」」、默认「说说你的想法，或让我继续优化…」、生成中「正在生成中，请稍候…」且禁用输入。验证：三态占位文案与禁用属性正确。
- [ ] 8.3 发送按钮 44×44、圆角 22、主色，位于 composer 内右侧；有内容且非生成中时可用。验证：空白输入时发送不可用，输入后可用。

## 9. 测试与校验

- [ ] 9.1 新增 `frontend/src/__tests__/components/conversation-flow-states.test.tsx`：覆盖五态互斥（空态 / 澄清 / 生成中 / 失败 / 已生成）、会话头部标题与「查看行程」入口的显隐、输入区三态。验证：`npx vitest run src/__tests__/components/conversation-flow-states.test.tsx` 通过。
- [ ] 9.2 为 `deriveFlowState` 与方案比对逻辑补纯函数单测（不依赖渲染）。验证：`npx vitest run src/__tests__/lib/` 通过。
- [ ] 9.3 更新 `frontend/src/__tests__/components/conversation-input.test.tsx` 与 `conversation-detail.test.tsx` 中因形态变更失效的断言。验证：`npx vitest run` 全绿（既有的 3 个后端基线失败不计入前端）。
- [ ] 9.4 跑 `npx tsc --noEmit` 与 `npm run build`，确认无类型错误与预渲染错误。验证：两条命令 exit 0。
- [ ] 9.5 本地冒烟：新建会话 → 点东京 chip → 补全信息 → 生成 → 看内联方案 → 点「查看行程」→ 返回微调，五态切换无卡死。验证：手动走通全流程。

## 10. 陈旧契约同步（跨 capability 冲突 ①—④）

- [ ] 10.1 删除 `frontend/src/components/trips/conversation-input.tsx` 中「想调整行程？」提示条及其中的「微调行程」按钮（现约 339–352 行）：微调入口交由常驻底部的 composer 承载，画布无此提示条。验证：已生成行程的续聊态下不存在「微调行程」按钮元素。
- [ ] 10.2 后端回退标题统一为「新对话」：`backend/src/application/use_cases/conversation_use_cases.py:12` 的 `"新会话"` 改为 `"新对话"`，同步 `backend/src/presentation/schemas/conversations.py:21` 注释。验证：`grep -rn "新会话" backend/src` 无命中。
- [ ] 10.3 同步后端测试断言：`backend/tests/e2e/test_conversation_routes.py:42-43`、`backend/tests/integration/test_conversation_use_cases.py:107,117` 的「新会话」改为「新对话」。验证：`cd backend && ~/.local/bin/uv run pytest tests/e2e/test_conversation_routes.py tests/integration/test_conversation_use_cases.py` 通过。
- [ ] 10.4 只读视图不再提供跳转式「查看行程」入口：`conversation-detail.tsx` 保持视图内渲染行程内容（既有 `DayTimeline` 不动），不新增指向其他页面的入口。验证：只读视图内无 `/trips/` 开头的链接。
- [ ] 10.5 全仓核对：归档后 `grep -rn "详情页" openspec/specs/` 应只剩 `trips-list-ui:162` 一处否定表述（「不要求进入详情页才能删除」），其余指向已下线路由的活契约均已清除。验证：除该行外无输出。
