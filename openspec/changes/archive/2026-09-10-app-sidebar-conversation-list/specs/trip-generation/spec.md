# trip-generation Specification Deltas

## REMOVED Requirements

### Requirement: 我的行程卡片按状态导航至会话

**Reason**: 「我的行程」列表页（`/trips`）随本变更整体退役（见 `trips-list-ui` 退役与 `app-sidebar-ui` 会话列表化），该 requirement 的载体「列表卡片」已不存在；其描述的「按行程状态跳对应会话视图（PLANNING→续聊 / GENERATED→只读）」行为已由对话原生的会话主轴承载——会话本身即入口，「查看行程」由 `conversation-flow-ui` 提供，生成中/已生成/生成失败等态由 `conversation-flow-ui` 与 `conversation-session` 定义，无需再经卡片列表分派。

**Migration**: 导航目标行为保留在 `conversation-flow-ui` 的「查看行程」入口与 `conversation-session` 的会话视图状态呈现中；本 requirement 从 `trip-generation` 移除，避免与对话原生模型重复。
