# 设计说明：侧边栏会话列表化

本 change 把应用主导航侧边栏从「导航项形态」重写为「常驻会话列表形态」，并随同退役「我的行程」列表页（`/trips`）与 `trips-list-ui` capability。设计遵循已落地的 Ardot 画布（fileId `721827801420385`，现 10 页）与 `mine/sidebar-conversation-list-redesign.md`。

## 1. 侧边栏结构

沿用现有 `app-sidebar.tsx` 容器（宽 240、满高、白底、纵向 flex、底部用户区 `mt-auto` 贴底），**就地改写**为五段：

1. 品牌区：Logo 标记 + 产品名「Tripilot」（主色），保留不变。
2. 「＋ 新建会话」按钮：208×40、圆角 10、主色 `#2C6ECB` 填充、白字；点击调用 `api.conversations.create()` 后 `router.push('/conversations/{id}')`（创建新会话并进入；当前 `create_conversation` 始终新建会话，若需复用未生成行程的 pending 会话须另行实现）。
3. 会话列表区：可滚动容器，渲染 `ConversationSummary[]`（来自 `api.conversations.list()`）。
4. 分隔线：`#E2E8F0` 1px。
5. 底部用户区：头像 + 用户名 + 设置图标下拉菜单，保留不变。

**删除**：原「规划中」「我的行程」两个 navItem，及其选中态联动逻辑（`usePathname`/`useSearchParams` 推导）。

## 2. 会话列表组件

新增两个组件（沿用画布 `conversation-list-item` 原子组件结构，id `167:1`）：

- `conversation-list-item.tsx`：props `{ title, updatedAt, selected, hasTrip }`。
  - 普通态：标题 14px Noto SC + 时间 12px `#8A8F95`。
  - 选中态：`selected` → 浅主色底 `#E8F0FB` + 主色字 `#2C6ECB`。
  - 「已生成行程」标记：`hasTrip`（即 `trip_id` 非空）→ 标题右端浅主色底 pill、主色字 `#2C6ECB`、圆角 full。
- `conversation-list.tsx`：拉取列表、渲染 `conversation-list-item` 列表、空态轻量文案（「还没有会话，点击「新建会话」开始规划」）、点击进入 `/conversations/{id}`。

列表**不按状态筛选**，全部会话按更新时间倒序常驻展示（对齐画布与决策）。

**职责切分（避免与 `app-sidebar-ui` 重叠）**：本 capability（conversation-list-ui）负责「列表项视觉与点击进会话」；`app-sidebar-ui` 的「常驻会话列表」requirement 仅约束列表在侧边栏中的「存在性、可滚动、空态、选中态如何接入侧边栏布局」。列表项的具体外观（标题/时间/选中态配色/已生成标记）以本 capability 的组件实现为准，两份 spec 不重复规定像素级细节。

## 3. 后端契约：`ConversationSummary.trip_id`

`backend/src/presentation/schemas/conversations.py` 的 `ConversationSummary` 新增可选字段 `trip_id: UUID | None = None`（注意：`ConversationDetail` 已含 `trip_id`，**无需改动**）；其 `from_domain` 增加 `trip_id` 入参（参考 `ConversationDetail.from_domain` 的写法），列表 endpoint（routes/conversations.py 的 `list_conversations`）调用处同步传入。

**数据来源（关键）**：领域实体 `Conversation` **不持有** `trip_id`（外键仅挂在 `Trip.conversation_id` 单侧，见 `domain/entities/conversation.py` 注释），故**不得**读 `conversation.trip_id`。正确的填充方式是在列表查询中复用既有反查模式——`conversation_repository.get_with_messages` 已通过 `SELECT TripModel.id WHERE TripModel.conversation_id == ?` 反查行程——在 `list_by_user` 查询里按当前用户的所有会话**批量**带出各自 `trip_id`（一次查询，避免 N+1），再传入 `from_domain`。前端据 `trip_id` 是否为 `None` 决定是否渲染「已生成行程」标记。

## 4. 退役「我的行程」列表页

- 删除 `frontend/src/app/trips/`（含 `page.tsx`、`new/`、`layout.tsx`）与 `frontend/src/components/trips/*`（trip-list / trip-card / status-badge / trip-status-tabs 等）。
- 清理所有引用：路由表、AppShell 默认侧边栏槽、`trip-status-tabs` 测试、以及对 `/trips` 的 import / 导航跳转。
- `trips-list-ui` capability 整 capability 退役（delta REMOVED 全部 requirement）。

## 5. 测试策略（重要）

前端沙箱内 **jsdom 组件测试跑不了**（`START_TIMEOUT` 硬编码、超时），因此：

- 纯逻辑可测部分（如 `trip_id → hasTrip` 映射、列表排序）走 node 环境单测。
- 组件层用 `npx tsc --noEmit` + 静态核对替代。
- **改文案/删导航后务必 `grep` 既有测试旧断言**（如 `app-sidebar.test.tsx` 中「我的行程」「规划中」断言）并同步改写，避免假绿。
- 浏览器手工冒烟由用户在本地执行。

## 6. 验收对齐

- 侧边栏：品牌区 + ＋新建会话 + 会话列表 + 分隔线 + 用户区，无「规划中/我的行程」。
- 列表项：标题+时间、选中态、`trip_id` 非空时「已生成行程」标记。
- 点列表项进 `/conversations/{id}`；点「＋ 新建会话」创建并跳转。
- 全站无 `/trips` 路由残留、`trips-list-ui` 从 specs 移除。
