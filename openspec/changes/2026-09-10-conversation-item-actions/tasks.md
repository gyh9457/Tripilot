## 1. 后端：数据模型与仓库

- [ ] 1.1 `domain/entities/conversation.py`：`Conversation` 增加 `title: str | None = None`；`ConversationListItem.title` 改为 `conversation.title or derive_title(first_message_content)`。验证：`basedpyright` 无报错。
- [ ] 1.2 `infrastructure/persistence/models.py`：`ConversationModel` 增加 `title: str | None = Field(default=None, max_length=255)` 与 `deleted_at: datetime | None = Field(default=None, index=True)`；同步更新 `_model_to_conversation` / `_conversation_to_model` 携带 `title`。验证：字段与映射正确。
- [ ] 1.3 `conversation_repository.py`：`list_by_user`、`get_with_messages`、`append_message` 增加 `deleted_at IS NULL` 过滤；新增 `get_by_id(conversation_id, user_id)`、`update(conversation)`（定向置 `title`）、`soft_delete(conversation_id, user_id) -> bool`。验证：单测构造已软删会话确认列表不含、详情/追加 404。
- [ ] 1.4 迁移：新增 `conversations.title` 与 `conversations.deleted_at` 列（`down_revision = d4e5f6a7b8c9`，`deleted_at` 建索引）。验证：`alembic upgrade head` 成功。

## 2. 后端：用例、schema、路由

- [ ] 2.1 `conversation_use_cases.py`：新增 `rename_conversation(conversation_id, user_id, title)`（`get_by_id` → 设 `title` → `update`）与 `delete_conversation(conversation_id, user_id)`（`soft_delete`，影响 0 行抛 `ConversationNotFoundError`）。验证：单测覆盖重命名/删除/越权 404。
- [ ] 2.2 `schemas/conversations.py`：新增 `ConversationRename`（`title` 去空白、`min_length=1`、`max_length=TITLE_MAX_LENGTH`）。验证：空白/超长返回 422。
- [ ] 2.3 `routes/conversations.py`：新增 `PATCH /{conversation_id}`（`response_model=ConversationSummary`）与 `DELETE /{conversation_id}`（204）。验证：e2e 覆盖成功与 404。

## 3. 前端：列表项操作

- [ ] 3.1 `lib/api.ts`：`conversations` 增加 `rename(id, title)` 与 `delete(id)`。验证：`npx tsc --noEmit` 通过。
- [ ] 3.2 `conversation-list-item.tsx`：容器 `group relative`；主点击区 `<Link>`；右端绝对定位受控 `DropdownMenu`（kebab，`group-hover` 显示）；菜单含「重命名」「删除(destructive，色 `#D64545`)」；重命名就地 `<Input>`（Enter/失焦保存、Esc 取消）；删除触发 `Dialog` 确认。验证：四态渲染 + 交互。
- [ ] 3.3 `conversation-list.tsx`：透传 `onRenamed(id, title)` / `onDeleted(id)`；`onDeleted` 移除项，并对当前会话 `router.push('/')`。验证：删除当前会话跳转、非当前仅移除。

## 4. 测试与验证

- [ ] 4.1 后端 integration：rename（覆盖/越权 404）、delete（软删/列表过滤/越权 404）用例。
- [ ] 4.2 后端 e2e：`PATCH`/`DELETE` 成功路径与 404、重命名空白 422。
- [ ] 4.3 前端：`conversation-list-item.test.tsx` 增补 kebab 菜单、重命名、删除断言（本地 jsdom 运行；沙箱仅 `tsc` 核对）。改交互后务必 `grep` 既有侧边栏测试旧断言同步。
- [ ] 4.4 `npx tsc --noEmit`、`npm run lint`、`openspec validate` 通过；运行后端测试套件确认无新增回归（基线 3 个既有失败除外）。
