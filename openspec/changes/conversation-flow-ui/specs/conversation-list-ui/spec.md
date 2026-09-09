# conversation-list-ui Specification Deltas

## ADDED Requirements

### Requirement: 会话只读回放呈现消息与行程

应用应当提供会话详情视图，渲染所选会话的已存储消息历史（含 AI 解析结果）且不触发任何 LLM 调用；若会话已关联行程，视图应当呈现该行程的结构化内容（语义见 `conversation-session` 的「只读会话视图渲染行程时间线」），不再提供跳转至其他页面的「查看行程」入口。

#### Scenario: 打开会话渲染历史

- **WHEN** 用户打开一个会话
- **THEN** 应用展示该会话的全部已存储消息（按时间升序），且不发起任何 LLM 请求

#### Scenario: 关联行程时呈现行程内容

- **WHEN** 所打开的会话已关联行程
- **THEN** 视图呈现该行程的结构化内容，不提供跳转至其他页面的「查看行程」入口

#### Scenario: 未关联行程时仅呈现消息

- **WHEN** 所打开的会话未关联行程
- **THEN** 视图仅呈现消息历史，不呈现行程区块

## REMOVED Requirements

### Requirement: 会话详情只读回放

**Reason**: 该要求中的「查看行程」入口指向行程详情页，该页面已下线；且只读视图本身就是行程内容的呈现面，再提供跳转入口既无意义也未实现。

**Migration**: 消息回放与「关联行程时呈现行程内容」的要求迁移至本 capability 的「会话只读回放呈现消息与行程」；行程内容的渲染语义由 `conversation-session` 的「只读会话视图渲染行程时间线」定义。
