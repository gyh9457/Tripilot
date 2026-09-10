# conversation-session Specification Deltas

## ADDED Requirements

### Requirement: 重命名会话

系统应当允许当前认证用户更新其自有会话的标题：通过 `PATCH /conversations/{id}` 提供显式 `title`，该值优先于由首条用户消息派生的标题（覆盖语义）；仅会话归属用户可重命名。重命名不改动会话的最近活动时间（保持列表排序稳定）。

#### Scenario: 重命名覆盖派生标题

- **WHEN** 认证用户对其自有会话发起 `PATCH /conversations/{id}` 并携带 `title`
- **THEN** 系统将该会话标题设为该覆盖值，后续列表与详情均返回该覆盖标题而非派生标题

#### Scenario: 标题为空或超长被拒

- **WHEN** 请求 `title` 为空（去空白后）或超过长度上限（30 字符）
- **THEN** 系统返回 422，不修改会话

#### Scenario: 越权重命名被拒

- **WHEN** 用户重命名不属于自己的会话
- **THEN** 系统返回 404，不泄露该会话的存在性

### Requirement: 软删会话

系统应当允许当前认证用户删除其自有会话：通过 `DELETE /conversations/{id}` 将会话标记为软删（置 `deleted_at`），而非物理删除；软删后的会话不再出现在该用户的会话列表中，其详情亦不可读取（返回 404）。仅会话归属用户可删除。

#### Scenario: 软删后退出列表

- **WHEN** 认证用户删除其自有会话
- **THEN** 该会话被标记为软删，后续其会话列表不再包含该会话

#### Scenario: 软删后详情不可读

- **WHEN** 用户请求已被软删会话的详情
- **THEN** 系统返回 404，不泄露该会话的存在性

#### Scenario: 越权删除被拒

- **WHEN** 用户删除不属于自己的会话
- **THEN** 系统返回 404，不泄露该会话的存在性
