# trip-generation Specification

## Purpose
Trip generation runs in the background so users are not blocked waiting for the LLM, with live status pushed to the client.

## Requirements

### Requirement: 行程创建立即返回

系统 SHALL 在收到有效的行程创建请求后立即返回 `status=generating` 的行程,不在请求内执行生成。创建请求**可选**携带所属会话标识(`conversation_id`);携带时,新行程归属该会话(1:1,且会话须归属同一用户);不携带时行程不关联会话,向后兼容既有创建路径。

#### Scenario: 创建成功返回 generating

- **WHEN** 已登录用户提交有效的行程创建请求
- **THEN** 系统返回 201,行程 `status` 为 `generating`,且请求不等待 LLM 生成完成

#### Scenario: 携带会话创建行程

- **WHEN** 已登录用户在创建行程时指定一个其有权访问的会话
- **THEN** 系统创建行程并将其 `conversation_id` 设为该会话

#### Scenario: 不携带会话亦合法

- **WHEN** 已登录用户创建行程但未指定 `conversation_id`
- **THEN** 系统正常创建行程,`conversation_id` 为空,行为与既有路径一致

#### Scenario: 会话归属校验

- **WHEN** 用户指定的会话不属于该用户
- **THEN** 系统拒绝创建行程

### Requirement: 后台异步生成行程

系统 SHALL 在后台任务中执行行程生成;成功后 SHALL 将行程 `status` 置为 `draft` 并持久化生成内容,失败时 SHALL 置为 `failed` 并持久化。

#### Scenario: 生成成功

- **WHEN** 后台生成任务成功
- **THEN** 系统将行程 `status` 更新为 `draft` 并保存生成的天与条目

#### Scenario: 生成失败

- **WHEN** 后台生成任务抛出异常
- **THEN** 系统将行程 `status` 更新为 `failed` 并持久化

### Requirement: 状态事件发布

系统 SHALL 在行程生成状态发生变化时发布可订阅的状态事件,供实时推送使用。

#### Scenario: 状态跃迁发布事件

- **WHEN** 行程状态从 `generating` 变为 `draft` 或 `failed`
- **THEN** 系统发布一条包含该行程标识与新状态的事件

### Requirement: 实时状态流

系统 SHALL 提供行程状态流端点,向已认证且拥有该行程的客户端推送状态,直到到达终态(`draft`/`failed`)。

#### Scenario: 订阅生成中的行程

- **WHEN** 客户端连接一个 `status=generating` 的行程的状态流
- **THEN** 客户端立即收到当前状态,并持续收到后续状态事件

#### Scenario: 到达终态后关闭

- **WHEN** 行程状态变为 `draft` 或 `failed`
- **THEN** 系统推送终态事件后关闭连接

#### Scenario: 已终态的行程

- **WHEN** 客户端连接一个已处于 `draft`/`failed` 的行程的状态流
- **THEN** 系统立即推送当前终态事件并关闭连接

### Requirement: 状态流访问控制

系统 SHALL 仅允许行程所有者访问其状态流。

#### Scenario: 未认证访问被拒

- **WHEN** 未认证客户端请求状态流
- **THEN** 系统返回 401

#### Scenario: 非所有者访问被拒

- **WHEN** 已认证客户端请求不属于自己的行程状态流
- **THEN** 系统返回 404,不泄露该行程的存在性

### Requirement: 详情页实时状态呈现

系统 SHALL 在行程详情页订阅状态流,对 `generating` 状态的行程显示明确的生成中加载指示(而非空白或仅静态徽章),并在状态到达终态(`draft`/`failed`)后自动更新页面,无需用户手动刷新。

#### Scenario: 生成中打开详情页显示加载态

- **WHEN** 客户端打开 `status=generating` 的行程详情页
- **THEN** 系统显示生成中加载指示(如骨架屏或 spinner),而非空白或仅静态徽章

#### Scenario: 收到终态后自动渲染行程

- **WHEN** 状态流推送 `draft` 或 `failed`
- **THEN** 系统自动将状态更新为对应终态,且 `draft` 时自动渲染 days,不要求用户刷新

#### Scenario: 生成失败呈现失败态

- **WHEN** 状态流推送 `failed`
- **THEN** 系统显示生成失败状态,且 days 为空

### Requirement: 生成结果的结构化校验

系统 SHALL 以单一来源的输出契约(Pydantic 模型 `TripPlan`)解析行程生成结果,该契约 SHALL 同时用于生成 prompt 中的 JSON Schema 与结果的解析校验;解析结果 SHALL 满足:`days` 为必填字段。

#### Scenario: 输出符合契约时解析成功

- **WHEN** LLM 输出符合 `TripPlan` 契约的 JSON
- **THEN** 系统解析为结构化的天与条目并用于生成行程

#### Scenario: 输出缺少 days 字段时判定为无效

- **WHEN** LLM 输出的 JSON 缺少 `days` 字段
- **THEN** 系统判定该次生成无效,并把具体校验错误纳入修正依据

### Requirement: 生成结果的业务校验

系统 SHALL 对解析后的行程执行业务校验,校验内容 SHALL 包括:天数非空、天数与行程日期区间的天数相等、每天至少包含一个条目。

#### Scenario: 天数与日期区间不符

- **WHEN** 生成结果的天数与行程日期区间的天数不相等
- **THEN** 系统判定该次生成无效,并产出指明天数不符的校验错误

#### Scenario: 某天不含任何条目

- **WHEN** 生成结果中存在不含任何条目的天
- **THEN** 系统判定该次生成无效,并产出指明该天为空的校验错误

### Requirement: 校验失败后带错误原因自我修正

系统 SHALL 在生成结果未通过校验时重新生成,且重新生成时 SHALL 把上一次的具体校验错误一并提供给模型;重试次数 SHALL 有上限(最多 2 次尝试)。

#### Scenario: 重试时携带错误原因

- **WHEN** 上一次生成未通过校验且仍有重试次数
- **THEN** 系统重新生成,且请求中包含上一次的具体校验错误

#### Scenario: 重试后通过

- **WHEN** 重新生成的结果通过全部校验
- **THEN** 系统采用该结果生成行程,行程 `status` 置为 `draft`

#### Scenario: 重试次数用尽仍不通过

- **WHEN** 生成结果在达到重试上限后仍未通过校验
- **THEN** 系统抛错并使行程 `status` 置为 `failed`,且抛出的错误携带累计的校验错误

### Requirement: 生成重试不增加额外调用轮次

系统 SHALL 在生成成功时只执行一次生成请求,在需要重新生成时至多再执行一次。

#### Scenario: 首次即通过

- **WHEN** 首次生成结果通过全部校验
- **THEN** 系统仅执行 1 次生成请求

#### Scenario: 重试一次后通过

- **WHEN** 首次生成未通过校验、第二次通过
- **THEN** 系统共执行 2 次生成请求

### Requirement: 行程详情包含所属会话标识

系统 SHALL 在行程详情响应中包含其所属会话标识(`conversation_id`,若存在),使调用方能够据此在会话上下文中呈现行程。

#### Scenario: 返回行程所属会话

- **WHEN** 请求一个已归属会话的行程详情
- **THEN** 响应中包含其 `conversation_id`

#### Scenario: 无归属行程不含会话标识

- **WHEN** 请求一个未关联会话的行程详情
- **THEN** 响应中 `conversation_id` 为空或省略
