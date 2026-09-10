## 1. 后端：`ConversationSummary.trip_id`

- [ ] 1.1 在 `backend/src/presentation/schemas/conversations.py` 的 `ConversationSummary` 新增可选字段 `trip_id: UUID | None = None`（注意：`ConversationDetail` 已含 `trip_id`，无需改动）；同步将 `ConversationSummary.from_domain` 增加 `trip_id` 入参（参考 `ConversationDetail.from_domain` 写法），并更新列表 endpoint（routes/conversations.py `list_conversations`）的调用处。验证：`basedpyright` 无报错。
- [ ] 1.2 列表路径经「按 conversation_id 反查 Trip」填充 `trip_id`：在 repository 的 `list_by_user` 查询中复用既有反查模式（见 `conversation_repository.get_with_messages` 的 `TripModel` 反查），为每个会话批量带出 `trip_id`（避免 N+1），传入 `from_domain`；**不得**读取 `conversation.trip_id`（领域实体 `Conversation` 不持有该反向引用，见 `domain/entities/conversation.py`）。验证：单测构造「已关联行程」「未关联」两例，断言 `ConversationSummary.trip_id` 分别为非空 / `None`。
- [ ] 1.3 运行后端测试套件（基线已知的 3 个既有失败除外），确认无新增回归。

## 2. 侧边栏会话列表化

- [ ] 2.1 改写 `frontend/src/components/layout/app-sidebar.tsx`：移除「规划中」「我的行程」两个 navItem 及其选中态联动逻辑；保留品牌区与底部用户区。验证：组件渲染后只含品牌区、新建会话按钮、列表区、分隔线、用户区五段。
- [ ] 2.2 「＋ 新建会话」按钮：208×40、圆角 10、主色 `#2C6ECB` 填充、白字；点击 `api.conversations.create()` 后 `router.push('/conversations/{id}')`。验证：按钮尺寸正确，`closest('a'|'button')` 触发创建并跳转。
- [ ] 2.3 分隔线：1px `#E2E8F0`，位于列表区与用户区之间。验证：视觉与画布一致。

## 3. 会话列表组件

- [ ] 3.1 新增 `frontend/src/components/layout/conversation-list-item.tsx`：props `{ title, updatedAt, selected, hasTrip }`；普通态标题 14px Noto SC + 时间 12px `#8A8F95`；`selected` → 浅主色底 `#E8F0FB` + 主色字；`hasTrip` → 右端浅主色底 pill「已生成行程」主色字圆角 full。验证：构造四态（普通 / 选中 / 已生成 / 选中+已生成）渲染正确。
- [ ] 3.2 新增 `frontend/src/components/layout/conversation-list.tsx`：调用 `api.conversations.list()` 拉取全部会话、按更新时间倒序渲染列表项；空态轻量文案（「还没有会话，点击「新建会话」开始规划」）；点击进入 `/conversations/{id}`。验证：mock 列表数据下渲染正确，空态文案在无数据时呈现。
- [ ] 3.3 将 `conversation-list` 嵌入侧边栏列表区；`hasTrip` 由 `ConversationSummary.trip_id` 是否为 `None` 推导。验证：`trip_id` 非空项显示「已生成行程」标记，空项不显示。

## 4. 退役「我的行程」列表页

- [ ] 4.1 删除 `frontend/src/app/trips/`（含 `page.tsx`、`new/`、`layout.tsx`）与 `frontend/src/components/trips/*`（trip-list / trip-card / status-badge / trip-status-tabs 等）。验证：目录已不存在。
- [ ] 4.2 清理引用：路由表、`AppShell` 默认侧边栏槽、任何指向 `/trips` 的 import / 导航跳转、`trip-status-tabs` 相关测试。验证：项目内无 `/trips`、`@/components/trips`、`useTrips` 等残留引用（`grep` 确认）。
- [ ] 4.3 同步退役 `trips-list-ui` capability：本 change 的 delta 已 REMOVED 其全部 requirement，归档后该 capability 目录从主 specs 移除。验证：归档后 `openspec/specs/trips-list-ui` 不存在。
- [ ] 4.4 同步清理 `trip-generation` 中随 `/trips` 退役而悬空的 requirement：本 change 已在 `specs/trip-generation` 以 REMOVED delta 移除 `我的行程卡片按状态导航至会话`；归档后 `grep -rn "我的行程卡片按状态导航至会话" openspec/specs` 应无结果，且其导航目标行为已由 `conversation-flow-ui` 的「查看行程」承载。

## 5. 测试与验证

- [ ] 5.1 `grep -rn "我的行程\|规划中\|/trips\|@/components/trips" frontend/src/__tests__` 找出旧断言，改写 `app-sidebar.test.tsx`（移除导航项断言、新增会话列表与「＋ 新建会话」正向断言）；删除 `trip-status-tabs`/`trip-card` 等已下线组件的测试。验证：用例不依赖已下线代码。
- [ ] 5.2 纯逻辑单测（node 环境）：`trip_id → hasTrip` 映射、列表按更新时间倒序。验证：`npx vitest run`（node config）通过。
- [ ] 5.3 运行 `npx tsc --noEmit`，确认无类型错误（沙箱 jsdom 组件测试不跑，仅静态核对）。
- [ ] 5.4 `npm run lint` 无新增告警。
- [ ] 5.5 浏览器手工冒烟（用户本地）：已登录全站出现会话列表侧边栏；点列表项进 `/conversations/{id}`；点「＋ 新建会话」创建并跳转；无「规划中/我的行程」；`/trips` 直接访问 404。

## 6. 收尾

- [ ] 6.1 `openspec validate` 通过（三份 delta 格式正确、requirement 名存在）。
- [ ] 6.2 提交遵循 `AGENTS.md`：先 `docs/chore` 再 `feat`，subject 祈使句无句号、无 Co-Authored-By；提交前等用户同意。
- [ ] 6.3 `openspec archive --yes` 合并 delta 入主 specs；归档后核对 `conversation-list-ui/spec.md` 与 `app-sidebar-ui/spec.md` 的 Purpose 仍为会话列表形态（本 change 已直接改两处主 spec Purpose，归档不应覆盖）；并核对 `trips-list-ui` 与 `trip-generation` 被 REMOVED 的 requirement 已不在主 specs 中。
