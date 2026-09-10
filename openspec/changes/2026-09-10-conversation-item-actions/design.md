# 设计说明：会话列表项操作（重命名 / 删除）

本 change 为侧边栏常驻会话列表的列表项补全「重命名」与「删除」两项管理操作，交互对齐 Ardot 画布 `conversation-list-item`（`167:1`，含 `kebabIcon`）与 `conversation-item-menu`（`183:5`：140×84 白底、圆角 8、1px 边框 `#E2E8F0`、含分隔线、重命名 `#1A1E21`、删除 `#D64545`）。

## 1. 交互形态（前端）

沿用 `conversation-list-item.tsx`（`167:1` 原子组件结构），新增 hover 操作入口：

- **容器**：`group relative` 的 `div`；主点击区为 `<Link>`（进入会话），右端绝对定位一个 `DropdownMenu` 触发器（kebab），与 Link 平级、互不嵌套（避免嵌套 `<a>/<button>`）。
- **kebab 显隐**：默认 `opacity-0`，`group-hover:opacity-100`；菜单打开时常驻 `opacity-100`（通过受控 `open` 状态联动）。
- **菜单**：复用 `components/ui/dropdown-menu`（Base UI，与 `settings-menu` 同款），`DropdownMenuTrigger` 用 `render={<button/>}` 包自定义按钮；`DropdownMenuContent` 宽 140（inline style 覆盖 anchor 宽度），含「重命名」与「删除(destructive)」。删除项文字/图标色覆盖为画布红 `#D64545`（对齐 `settings-menu` 的「重实还原」做法）。
- **重命名（就地编辑）**：点击「重命名」关闭菜单并切到输入态——列表项整项变为 `<Input>`（预填当前标题、自动聚焦并全选）；回车/失焦提交，`Esc` 取消。提交调用 `api.conversations.rename(id, next)`，成功回调 `onRenamed(id, next)` 更新父列表标题；失败保留编辑态。标题为空或与现标题相同则直接退出编辑（不发请求）。
- **删除（确认）**：点击「删除」打开 `Dialog` 确认框（标题「删除会话」+ 说明 + 取消/删除按钮）；确认调用 `api.conversations.delete(id)`，成功回调 `onDeleted(id)` 从列表移除并关闭对话框。`Dialog` 复用 `components/ui/dialog`（Base UI）。
- **删除当前会话跳转**：`conversation-list.tsx` 的 `onDeleted` 在移除项后，若被删 `id` 等于当前路径中的会话 `id`，则 `router.push('/')` 跳离已删会话视图。

## 2. 标题覆盖（后端 D1）

`Conversation` 实体新增可空字段 `title`；列表/摘要的 `title` 解析改为「覆盖值优先，否则派生」：

```
ConversationListItem.title = conversation.title or derive_title(first_message_content)
```

即用户显式重命名后返回覆盖值，未重命名时退回首条消息派生（保持既有 `design D6` 行为，不改 `derive_title` 逻辑）。`ConversationSummary.from_domain` 透传解析后的 `title`，前端列表项原样展示。

## 3. 软删（后端 D2，对齐 Trip 模型）

删除采用软删，与 `trips.deleted_at` 约定一致，避免硬删丢失对话历史：

- `ConversationModel` 新增 `deleted_at`（nullable，带索引）。
- `list_by_user` 与 `get_with_messages`（及 `append_message` 的存在性校验）增加 `deleted_at IS NULL` 过滤：软删会话不再出现在列表、详情返回 404、不可追加消息。
- `soft_delete(conversation_id, user_id)`：仅对归属用户且未软删的会话 `UPDATE ... SET deleted_at = now`；影响 0 行即抛 `ConversationNotFoundError`（映射 404）。

## 4. 重命名不扰动排序（后端 D3）

`rename` 仅更新 `title` 列，不写 `updated_at`，使会话在列表中的排序位置保持稳定（用户重命名不应把会话顶到列表最前）。`update` 用定向 `UPDATE` 仅置 `title`。

## 5. 标题校验（后端 D4）

`ConversationRename.title` 在 schema 层 `field_validator` 去空白并拒绝空白（空白 → 422）；`max_length` 复用实体层 `TITLE_MAX_LENGTH = 30`（与派生截断上限一致），超长 → 422。

## 6. 验收对齐

- 列表项 hover 显示 kebab；点开菜单含「重命名」「删除」；点列表其余区域仍进会话。
- 重命名就地输入框可保存/取消；保存后列表项标题更新、后端返回覆盖标题。
- 删除弹确认；确认后列表项消失；删当前会话跳首页；越权/不存在返回 404。
- 软删会话不再出现在列表、详情 404；标题覆盖优先于派生。
