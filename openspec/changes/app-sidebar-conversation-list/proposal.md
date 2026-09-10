## Why

Ardot 画布已确定应用主导航以「会话」为轴：左侧边栏自上而下为品牌区、「＋ 新建会话」主色按钮、常驻会话列表（标题 + 最后更新时间，已关联行程的标「已生成行程」）、分隔线、底部用户区；原先的「规划中」「我的行程」导航项已移除，行程资产改由来源会话经「查看行程」访问。

当前 `app-sidebar-ui` 与 `conversation-list-ui` 两个 spec 仍描述旧形态（2026-09-08 的变更把侧边栏从会话列表翻成了导航项形态），与画布决策、与已落地的画布 10 页侧边栏均不一致。本变更把 spec 推回到会话列表方向，使规范、代码、画布三处重新对齐——这是一次正常的规范追平，不是另起方向。

## What Changes

- 应用主导航侧边栏改为以常驻会话列表为核心：白底满高，自上而下依次为品牌区（产品标记与产品名）、「＋ 新建会话」主色按钮、可滚动会话列表、分隔线、底部用户区。
- 会话列表项呈现标题与最后更新时间；当前打开的会话呈选中态（浅主色底 + 主色字）；会话已关联行程时于标题右端呈现「已生成行程」标记（浅主色底 + 主色字，圆角 full）。
- 「＋ 新建会话」调用后端创建会话并跳转该会话视图（创建新会话并进入；若需复用未生成行程的 pending 会话须另行实现），取代原先指向根路径对话视图的「规划中」按钮。
- 移除侧边栏中的「规划中」按钮与「我的行程」导航项，侧边栏不再提供进入行程列表页的入口。
- 底部用户区保留：头像、用户名与设置图标（点击弹出含「系统设置」「退出登录」的下拉菜单，不触发导航）。
- 会话列表数据由 `api.conversations.list()` 提供；「已生成行程」标记依赖后端 `ConversationSummary` 携带 `trip_id`（可为空，空时不呈现标记）。

## Capabilities

### New Capabilities

无。

### Modified Capabilities

- `app-sidebar-ui`：将侧边栏从「导航项形态」改为「会话列表形态」。移除「规划中 / 我的行程」两项导航及其选中态联动要求，新增「常驻会话列表」要求（列表项标题、更新时间、选中态、「已生成行程」标记），「＋ 新建会话」按钮作为唯一主行动入口。品牌区与底部用户区要求保持不变。
- `conversation-list-ui`：翻转 Purpose 中关于「本 capability 不承载会话列表、侧边栏不再呈现会话列表」的声明，改为由本 capability 定义侧边栏常驻会话列表的呈现与交互；会话的创建、消息持久化与只读回放要求保持不变。
- `trips-list-ui`：**本变更内整 capability 退役**（REMOVED）。原因：「我的行程」列表页（`/trips`）及其 Ardot 画布来源（第 1 页 `3:90`）已移除，行程资产改由来源会话经「查看行程」访问，该 capability 失去所指。退役同时删除对应的代码与组件。
- `trip-generation`：移除 `我的行程卡片按状态导航至会话` requirement。原因：其载体「我的行程」列表卡片已随本变更退役；按状态跳会话视图的行为已由对话原生的会话主轴与 `conversation-flow-ui` 的「查看行程」承载，无需经卡片列表分派（delta 见本 change 的 `specs/trip-generation`）。

> 范围说明（用户 2026-09-09 拍板）：① `trips-list-ui` 退役与 `/trips` 页面、`components/trips/*` 的删除**并入本变更**，不再作为后续独立变更；② 后端 `ConversationSummary.trip_id` 字段补全**也并入本变更**，不作为 TODO 占位。

## Impact

- `frontend/src/components/layout/app-sidebar.tsx`（由导航项形态改为会话列表形态；嵌入会话列表与「＋ 新建会话」按钮）
- `frontend/src/components/layout/conversation-list.tsx` 与 `conversation-list-item.tsx`（新增：会话列表与列表项组件）
- `frontend/src/__tests__/components/app-sidebar.test.tsx`（侧边栏断言随形态变更同步调整，移除「规划中 / 我的行程」相关断言，新增会话列表与「＋ 新建会话」正向断言）
- 后端 `backend/src/presentation/schemas/conversations.py` 的 `ConversationSummary` 补充 `trip_id` 字段（可选；`ConversationDetail` 已含该字段，无需改动），由列表路径经「按 conversation_id 反查 Trip」填充，以驱动「已生成行程」标记
- 删除 `frontend/src/app/trips/`、`frontend/src/app/trips/new/` 页面与 `frontend/src/components/trips/*`（trip-list / trip-card / status-badge / trip-status-tabs 等），并清理所有引用（路由、导航、import）
- 后端无其他改动（trip_id 仅新增可选字段，不破坏既有契约）
