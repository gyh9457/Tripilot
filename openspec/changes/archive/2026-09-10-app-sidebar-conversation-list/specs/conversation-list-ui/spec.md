# conversation-list-ui Specification Deltas

## MODIFIED Requirements

### Requirement: 会话只读回放呈现消息与行程

应用应当提供会话详情视图，渲染所选会话的已存储消息历史（含 AI 解析结果）且不触发任何 LLM 调用；若会话已关联行程，视图应当呈现该行程的结构化内容（语义见 `conversation-session` 的「只读会话视图渲染行程时间线」），并提供「查看行程」入口跳转至该行程。

#### Scenario: 打开会话渲染历史

- **WHEN** 用户打开一个会话
- **THEN** 应用展示该会话的全部已存储消息（按时间升序），且不发起任何 LLM 请求

#### Scenario: 关联行程时呈现行程内容

- **WHEN** 所打开的会话已关联行程
- **THEN** 视图呈现该行程的结构化内容，并提供「查看行程」入口，点击跳转至该行程详情

#### Scenario: 未关联行程时仅呈现消息

- **WHEN** 所打开的会话未关联行程
- **THEN** 视图仅呈现消息历史，不呈现行程区块与「查看行程」入口
