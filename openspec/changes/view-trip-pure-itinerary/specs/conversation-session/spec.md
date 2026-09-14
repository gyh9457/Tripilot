# conversation-session Specification Deltas

## MODIFIED Requirements

### Requirement: 只读会话视图渲染行程时间线

当用户以只读模式打开已生成行程所属会话时，会话视图应当渲染该行程的结构化行程时间线（按天的行程项），且不呈现对话历史消息，使已生成行程的行程内容可被重温查看。

#### Scenario: 只读模式渲染时间线

- **WHEN** 用户以只读模式打开已生成行程所属会话（如 `/conversations/[id]?readonly=1`）
- **THEN** 会话视图渲染该行程的结构化行程时间线，且不渲染对话消息

#### Scenario: 只读模式不渲染输入区

- **WHEN** 用户以只读模式打开会话
- **THEN** 视图不呈现可输入对话区，仅呈现行程内容（不渲染对话历史消息）
