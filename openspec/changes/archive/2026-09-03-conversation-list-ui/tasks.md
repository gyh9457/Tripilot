# conversation-list-ui 任务清单

> **执行顺序**：后端接口先行（前端依赖其返回字段）→ 前端类型与接口层 → 全局上下文 → 布局外壳 → 写入链路 → 只读回放页 → 全量验证。
> 每条任务均已内嵌验收方式；决策依据见 `design.md`（D1–D6），行为定义见 `specs/`。

## 1. 后端：会话列表派生标题（design D6）

- [ ] 1.1 修改 `backend/src/domain/interfaces/conversation_repository.py`，将 `list_by_user` 的返回类型改为 `list[tuple[Conversation, str | None]]`（会话 + 其首条用户消息内容，无用户消息时为 `None`）；验证：运行 `basedpyright backend/src` 无错误，仓储实现与调用方均已同步。
- [ ] 1.2 在 `backend/src/infrastructure/persistence/conversation_repository.py` 的 `list_by_user` 中用**单次查询**带出首条用户消息：用与会话表关联的标量子查询取「该会话中 `created_at` 最早且 role 为 user 的消息 id」，再外连消息表取其 `content`；验证：`tests/integration/test_conversation_repository.py` 新增用例——构造 3 个各带 2 条消息的会话，断言一次调用返回 3 条且首条用户消息内容正确。
- [ ] 1.3 新增轻量 SQL 计数工具（`tests/integration/` 下的上下文管理器，基于 SQLAlchemy `before_cursor_execute` 事件统计语句数），断言列表调用只产生 1 条 SQL；验证：把会话数从 3 增到 6，语句数仍为 1（证明无 N+1）。
- [ ] 1.4 在 `backend/src/application/use_cases/conversation_use_cases.py` 的 `list_conversations` 中把首条消息内容派生为标题：截断至 30 字符、超出以「…」结尾、无消息时回退为「新会话」；验证：`tests/integration/test_conversation_use_cases.py` 新增用例覆盖「超长内容被截断」「无用户消息回退占位文本」。
- [ ] 1.5 在 `backend/src/presentation/schemas/conversations.py` 的 `ConversationSummary` 增加 `title: str` 字段并由 `from_domain` 填入；验证：`tests/e2e/test_conversation_routes.py` 的列表断言中新增 `title` 校验（含回退值「新会话」）。

## 2. 后端：会话详情补 trip_id（design D1）

- [ ] 2.1 修改仓储层 `get_with_messages`，返回类型改为 `tuple[Conversation, list[Message], UUID | None] | None`：在会话与消息两次查询之后，追加一次针对行程表的查询（条件 `conversation_id == 传入会话 id` 且 `user_id == 当前用户`）取出行程 id；验证：`tests/integration/test_conversation_repository.py` 新增用例覆盖「已关联行程返回该 id」「未关联返回 None」「他人行程不会被匹配」。
- [ ] 2.2 应用层 `get_conversation` 透传 trip_id（返回值改为三元组）；验证：`tests/integration/test_conversation_use_cases.py` 断言详情用例返回的三元组第三个元素与预期一致。
- [ ] 2.3 在 `ConversationDetail` 增加 `trip_id: UUID | None` 字段并在 `from_domain` 中填入；验证：`tests/e2e/test_conversation_routes.py` 新增断言——已关联时返回行程 id 字符串、未关联时为 `null`，且越权访问仍返回 404（不泄露存在性）。
- [ ] 2.4 同步 `backend/src/presentation/routes/conversations.py` 中详情路由的组装逻辑以适配新返回值；验证：后端全量 `pytest` 通过，既有会话相关用例无回归。

## 3. 前端：类型与接口层

- [ ] 3.1 在 `frontend/src/types/index.ts` 增加 `ConversationSummary`（含 `title`）、`ConversationMessage`（`id`/`role`/`content`/`created_at`）、`ConversationDetail`（含 `messages` 与 `trip_id: string | null`）；验证：在 `frontend/` 下运行 `npx tsc --noEmit` 无错。
- [ ] 3.2 在 `frontend/src/lib/api.ts` 新增 `api.conversations` 分组：`create()`、`list()`、`get(id)`、`append(id, role, content)`，沿用现有 `request` 与 `credentials:'include'`；验证：`src/__tests__/lib/api.test.ts` 新增用例，mock `fetch` 后断言请求路径为 `/conversations`、`/conversations/{id}`、`/conversations/{id}/messages` 且 HTTP 方法正确。
- [ ] 3.3 给 `CreateTripRequest` 增加可选字段 `conversation_id?: string`；验证：`npx tsc --noEmit` 通过，且 `src/__tests__/lib/api.test.ts` 断言创建行程时该字段被序列化进请求体。

## 4. 前端：会话列表全局上下文（design D5）

- [ ] 4.1 新增 `frontend/src/lib/conversations-context.tsx`（`'use client'`）：暴露 `conversations`、`isLoading`、`refresh()`；仅在鉴权上下文给出用户时取数，未登录时保持空列表且不发请求；验证：`src/__tests__/lib/` 新增组件测试——mock `api.conversations.list`，断言 provider 渲染后 children 能拿到列表、`refresh()` 触发第二次取数、未登录时不发起任何请求。
- [ ] 4.2 在 `frontend/src/app/layout.tsx` 中把 `ConversationsProvider` 挂到 `AuthProvider` **内层**（Server Component 内嵌客户端 Provider，写法同现有 AuthProvider）；验证：`npm run build` 成功，且已登录时侧边栏能取到列表数据（由 5.3 的测试间接覆盖）。

## 5. 前端：根布局外壳与常驻侧边栏（design D4）

- [ ] 5.1 根布局在主体外层加横向布局容器：已登录时左列为固定宽度侧边栏、右列为内容区，未登录时只渲染内容区（登录/注册页形态不变）；验证：`src/__tests__/app/` 新增渲染测试——未登录时不出现侧边栏内容，已登录时出现。
- [ ] 5.2 新增 `frontend/src/components/layout/conversation-sidebar.tsx`（客户端组件）：顶部「新会话」入口链接到 `/`，「我的行程」导航链接到 `/trips`；验证：组件测试断言两个入口的 `href` 正确。
- [ ] 5.3 侧边栏列表区消费 `useConversations()`：每项渲染 `title` 并跳转 `/conversations/{id}`，当前会话高亮；取数中与空列表分别显示骨架占位与空态；验证：组件测试用 mock 列表断言标题文本与链接 `href` 正确，并断言空列表时展示空态文案。
- [ ] 5.4 回归验证加壳后 `/login`、`/register`、`/trips` 行为不变（无横向溢出、顶部栏不与侧边栏重叠）；验证：`npm run build` 通过 + 手工打开三个页面确认布局。

## 6. 前端：新对话页落到根路径并打通写入链路（design D2 / D7）

- [x] 6.1 把 `frontend/src/app/page.tsx` 从「重定向到 `/trips`」改为渲染对话输入组件，并用现有 `AuthGuard` 包裹（该路径不在 `/trips` 段下，未登录需跳登录页）；验证：页面测试断言已登录时渲染出输入框、未登录时跳转登录页。
- [x] 6.2 将 `frontend/src/app/trips/new/page.tsx` 改为重定向到 `/`（`/trips` 列表页有两处链接指向它，保留可达性）；验证：手工点击「我的行程 → 新建行程」落到根路径新对话页。
- [x] 6.3 在 `ConversationInput` 挂载时实现空会话复用（design D2）：先读浏览器会话级存储中记录的空会话 id，命中则沿用，未命中才调用 `api.conversations.create()` 并把新 id 写回存储；创建或复用得到 id 后调用 `useConversations().refresh()`，使侧边栏立即可见该会话；验证：组件测试断言——首次挂载调用一次 create、重新挂载同一组件时不再调用 create 而是复用已记录的 id，且两次都触发了 `refresh()`。
- [x] 6.4 在 `onConfirmRequested` 创建行程时携带 `conversation_id`（取自当前会话），成功后清除会话级存储中的空会话标记并调用上下文的 `refresh()`；验证：组件测试断言 `api.trips.create` 收到的 payload 含 `conversation_id`，且 `refresh` 被调用、存储标记被清除。
- [x] 6.5 在 `createRequirementAdapter` 增加可选 handler `getConversationId`（返回当前会话 id 或 null），并在每轮对话中：解析成功后、产出 AI 回复前，先追加用户消息（`role='user'`、content=本轮用户文本），再在确定 AI 回复文本后追加助手消息（`role='assistant'`、content=用户实际看到的回复文本）；`append` 失败仅记录、不阻断对话；无 conversation_id 时跳过写入；验证：适配器单测——mock `api.conversations.append`，断言一轮对话触发两次 append（先 user 后 assistant）、role 与 content 正确；append 抛错时仍正常 yield AI 回复；无 id 时不调用 append。
- [x] 6.6 在 `ConversationInput` 维护当前会话 id（ref/state，由 6.3 的创建或复用结果写入），并把 `getConversationId` 传给 adapter；验证：组件测试断言对话后 `append` 以与 6.3 一致的会话 id 被调用，且创建行程后该 id 仍正确。

## 7. 前端：会话详情只读回放页（design D3）

- [x] 7.1 新增 `frontend/src/app/conversations/[id]/page.tsx`：用 `AuthGuard` 包裹，读取路由参数后调用 `api.conversations.get(id)`；验证：页面测试断言以 mock 数据正常渲染，接口失败时展示错误态。
- [x] 7.2 新增自绘只读消息列表组件：按 `created_at` 升序渲染角色与内容（区分 user / assistant 气泡样式），**不引入任何输入框**，也不引用 assistant-ui 的 Thread；验证：组件测试断言消息条数与顺序正确，且容器内不存在 textbox 或可编辑元素。
- [x] 7.3 当详情返回的 `trip_id` 非空时渲染「查看行程」入口并跳转 `/trips/{trip_id}`，为空时不渲染；验证：组件测试分别以 `trip_id: 't-1'` 与 `null` 渲染，断言入口的出现与消失及链接 `href`。
- [x] 7.4 确认只读页不触发 LLM：页面不含任何调用 `/trips/parse` 或行程生成的代码路径；验证：组件测试用 fetch spy 断言挂载后未请求 `/trips/parse`。

## 8. 端到端与全量验证

- [x] 8.1 后端全量测试通过：先启动 Postgres 测试容器 `tripilot_test_pg`，再在 `backend/` 下运行 `./.venv/bin/python -m pytest -q`，全部用例通过。
- [x] 8.2 后端类型检查通过：在仓库根运行 `basedpyright backend/src`，结果为 0 errors。
- [x] 8.3 前端全量检查通过：在 `frontend/` 下 `npm run test` 通过、`npx tsc --noEmit` 无错、`npm run lint` 无新增告警、`npm run build` 成功。
- [ ] 8.4 手工冒烟：登录后根路径 → 发消息 → 确认需求生成行程 → 侧边栏出现带标题的会话 → 点开只读回放 → 点「查看行程」跳到行程详情；刷新后列表保持，反复进入根路径不堆积空会话。
