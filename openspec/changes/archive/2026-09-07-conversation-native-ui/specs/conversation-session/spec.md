# conversation-session Specification

## ADDED Requirements

### Requirement: 前端会话视图可续聊

系统 SHALL 在前端将历史会话（`/conversations/[id]`）渲染为可输入对话视图：挂载时锁定该会话的 `conversation_id`，提供输入框并复用既有规划编排（`requirement-adapter`：解析 → 确认 → 触发行程生成），使旧会话可继续与 AI 对话修改。该视图不再自建只读消息列表，由单 `ConversationInput` 组件以「续聊」模式承载。

#### Scenario: 打开历史会话呈现可输入视图

- **WHEN** 认证用户打开 `/conversations/[id]`
- **THEN** 前端挂载可输入对话组件并锁定该 `conversation_id`（非只读），复用既有规划编排

#### Scenario: 续聊提交补充需求触发生成

- **WHEN** 用户在续聊视图提交补充需求并完成确认
- **THEN** 前端复用既有规划编排（解析 → 确认 → 触发行程生成），针对该会话所属行程重新触发生成，并订阅状态流呈现进度

### Requirement: 渲染生成失败消息为对话式气泡

系统 SHALL 在前端将会话消息流中 `type=GENERATION_FAILED` 的消息渲染为助手失败消息（浅红气泡，语义色 `#FBECEC`/`#D64545`）并保留需求摘要；气泡内 SHALL 提供单个行内「重试生成」文本按钮（不堆交互控件），点击后针对该会话所属行程重新触发生成并订阅状态流。该消费行为承接本能力「会话消息类型字段」已登记的 `GENERATION_FAILED` 枚举。

#### Scenario: 生成失败消息渲染为失败气泡

- **WHEN** 会话消息流中存在 `type=GENERATION_FAILED` 的消息
- **THEN** 前端将其渲染为浅红助手失败气泡并保留需求摘要，不按普通对话消息处理

#### Scenario: 失败气泡提供行内重试

- **WHEN** 用户在该失败气泡内点击「重试生成」
- **THEN** 前端针对该会话所属行程重新触发生成，并订阅状态流呈现进度，不弹出独立错误卡
