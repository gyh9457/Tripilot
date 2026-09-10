## Why

会话列表（侧边栏常驻）已落地，但列表项只能点击进入会话，无法就地管理。长会话列表中的用户需要：① 重命名以个性化标识（当前标题由首条用户消息自动派生、不可改）；② 删除以清理不再需要的会话。Ardot 画布 `conversation-list-item`（`167:1`）已预留 `kebabIcon`（hover 显示三点菜单），`conversation-item-menu`（`183:5`）已定义含「重命名」「删除（红）」的菜单形态，本变更据此补全交互与后端支撑，使规范、代码、画布三处重新对齐。

## What Changes

- 前端：会话列表项 hover 时右端显示三点菜单入口（kebab）；点击展开下拉菜单，含「重命名」与「删除」两项。
  - 重命名：列表项就地切换为输入框，预填当前标题，回车/失焦保存、Esc 取消；保存调用 `PATCH /conversations/{id}`。
  - 删除：弹出确认对话框，确认后调用 `DELETE /conversations/{id}`（软删），成功后从列表移除；若删除的是当前打开会话，跳转至首页。
- 后端：新增两个端点
  - `PATCH /conversations/{id}`：以显式 `title` 覆盖自动派生标题（覆盖优先于首条消息派生）；校验非空、去空白、长度上限 30（与派生截断一致）。
  - `DELETE /conversations/{id}`：软删（置 `deleted_at`），列表与详情查询过滤已软删会话；越权/不存在返回 404。
- 数据模型：`conversations` 新增 `title`（可空，覆盖标题）与 `deleted_at`（可空，软删）两列。

## Capabilities

### New Capabilities

无。

### Modified Capabilities

- `conversation-list-ui`：新增列表项操作入口（hover kebab + 下拉菜单）、重命名（就地编辑）、删除（确认 + 列表移除 + 当前会话跳转）的交互要求。
- `conversation-session`：新增「重命名会话」（PATCH + 标题覆盖语义）与「软删会话」（DELETE + 列表/详情过滤）的端点与契约要求。

## Impact

- 前端：`conversation-list-item.tsx`（kebab + 菜单 + 就地重命名 + 删除确认）、`conversation-list.tsx`（回调 + 删除当前会话跳转）、`lib/api.ts`（rename/delete 方法）。
- 后端：`domain/entities/conversation.py`（title 字段 + 标题覆盖解析）、`infrastructure/persistence/models.py`（两列）、`conversation_repository.py`（过滤 + get_by_id/update/soft_delete）、`conversation_use_cases.py`（rename/delete）、`schemas/conversations.py`（ConversationRename）、`routes/conversations.py`（PATCH/DELETE）。
- 迁移：新增 `conversations.title` 与 `conversations.deleted_at` 列。
- 测试：后端 integration/e2e 增补重命名与删除用例；前端组件测试增补 kebab/菜单/重命名/删除断言。
