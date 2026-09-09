# trip-generation Specification

## Purpose
Trip generation runs in the background so users are not blocked waiting for the LLM, with live status pushed to the client.

## Requirements

### Requirement: 后台异步生成行程

系统 SHALL 在后台任务中执行行程生成;成功后 SHALL 将行程 `status` 置为 `GENERATED` 并持久化生成内容,失败时 SHALL 保持 `status` 为 `PLANNING` 并在所属会话写入一条 `type=GENERATION_FAILED` 的消息(详见「生成失败写入会话消息」需求),**不将失败持久化为终态**。

#### Scenario: 生成成功

- **WHEN** 后台生成任务成功
- **THEN** 系统将行程 `status` 更新为 `GENERATED` 并保存生成的天与条目

#### Scenario: 生成失败

- **WHEN** 后台生成任务抛出异常
- **THEN** 系统将行程 `status` 保持为 `PLANNING`,并在所属会话写入一条 `type=GENERATION_FAILED` 的消息;不将失败翻为终态

### Requirement: 状态事件发布

系统 SHALL 在行程生成状态发生变化时发布可订阅的状态事件,供实时推送使用。生成失败不再触发状态跃迁事件(行程保持 `PLANNING`)。

#### Scenario: 状态跃迁发布事件

- **WHEN** 行程状态从 `PLANNING` 变为 `GENERATED`
- **THEN** 系统发布一条包含该行程标识与新状态的事件

### Requirement: 实时状态流

系统 SHALL 提供行程状态流端点,向已认证且拥有该行程的客户端推送状态,直到到达终态(`GENERATED`)。`PLANNING` 为非终态,状态流在 `PLANNING` 期间保持连接,不因失败而关闭(失败信息由会话消息承载,见「生成失败写入会话消息」)。

#### Scenario: 订阅生成中的行程

- **WHEN** 客户端连接一个 `status=PLANNING` 的行程的状态流
- **THEN** 客户端立即收到当前状态,并持续收到后续状态事件

#### Scenario: 到达终态后关闭

- **WHEN** 行程状态变为 `GENERATED`
- **THEN** 系统推送终态事件后关闭连接

#### Scenario: 已终态的行程

- **WHEN** 客户端连接一个已处于 `GENERATED` 的行程的状态流
- **THEN** 系统立即推送当前终态事件并关闭连接

### Requirement: 状态流访问控制

系统 SHALL 仅允许行程所有者访问其状态流。

#### Scenario: 未认证访问被拒

- **WHEN** 未认证客户端请求状态流
- **THEN** 系统返回 401

#### Scenario: 非所有者访问被拒

- **WHEN** 已认证客户端请求不属于自己的行程状态流
- **THEN** 系统返回 404,不泄露该行程的存在性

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

系统 SHALL 在生成结果未通过校验时重新生成,且重新生成时 SHALL 把上一次的具体校验错误一并提供给模型;重试次数 SHALL 有上限(最多 2 次尝试)。重试成功后行程 `status` 置为 `GENERATED`;重试用尽仍不通过时,系统 SHALL 抛错、行程 `status` 保持 `PLANNING`,并在所属会话写入 `GENERATION_FAILED` 消息(不翻为终态)。

#### Scenario: 重试时携带错误原因

- **WHEN** 上一次生成未通过校验且仍有重试次数
- **THEN** 系统重新生成,且请求中包含上一次的具体校验错误

#### Scenario: 重试后通过

- **WHEN** 重新生成的结果通过全部校验
- **THEN** 系统采用该结果生成行程,行程 `status` 置为 `GENERATED`

#### Scenario: 重试次数用尽仍不通过

- **WHEN** 生成结果在达到重试上限后仍未通过校验
- **THEN** 系统抛错并使行程 `status` 保持 `PLANNING`,在所属会话写入 `type=GENERATION_FAILED` 的消息并附累计校验错误;不将失败翻为终态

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

### Requirement: 行程创建不阻塞生成

系统 SHALL 在收到有效的行程创建请求后立即返回 `status=PLANNING` 的行程,不在请求内执行生成;生成由后台任务承担(见「后台异步生成行程」需求)。

#### Scenario: 创建成功立即返回规划中

- **WHEN** 已登录用户提交有效的行程创建请求
- **THEN** 系统返回 201,行程 `status` 为 `PLANNING`,且请求不等待 LLM 生成完成

### Requirement: 行程必须归属会话

系统 SHALL 要求行程创建请求携带所属会话标识(`conversation_id`);行程与会话为 1:1 关系,行程不能脱离会话独立存在。未携带 `conversation_id` 的创建请求 SHALL 被拒绝;所指定的会话不归属该用户的创建请求 SHALL 被拒绝。

#### Scenario: 创建时归属会话

- **WHEN** 已登录用户在创建行程时指定一个其有权访问的会话
- **THEN** 系统创建行程并将其 `conversation_id` 设为该会话

#### Scenario: 未携带会话标识被拒

- **WHEN** 已登录用户创建行程但未指定 `conversation_id`
- **THEN** 系统拒绝创建行程

#### Scenario: 会话不属于该用户被拒

- **WHEN** 用户指定的会话不属于该用户
- **THEN** 系统拒绝创建行程

### Requirement: 生成失败写入会话消息

系统 SHALL 在后台生成任务失败时(含 LLM 异常、校验重试用尽等),于行程所属会话写入一条 `type=GENERATION_FAILED` 的会话消息,使失败原因与补救路径可通过对话流呈现;行程 `status` 保持 `PLANNING`。消息的 `type=GENERATION_FAILED` 中 `GENERATION_FAILED` 枚举值由本变更在 `conversation-session` 能力 ADDED 的「会话消息类型字段」需求定义,本需求引用之。行程必归属会话(见「行程必须归属会话」需求),故生成失败时总有目标会话可写入消息。

#### Scenario: 生成异常写入失败消息

- **WHEN** 后台生成因 LLM 异常失败
- **THEN** 系统在会话写入 `type=GENERATION_FAILED` 的消息,行程 `status` 保持 `PLANNING`

#### Scenario: 校验重试用尽写入失败消息

- **WHEN** 校验重试用尽仍不通过
- **THEN** 系统写入附累计校验错误的 `GENERATION_FAILED` 消息,行程 `status` 保持 `PLANNING`

### Requirement: 行程读取过滤软删除

系统 SHALL 在读取行程时过滤已软删除的行程——列表查询(`list_by_user`)仅返回 `deleted_at` 为空的行程,详情查询(`get_by_id`)对 `deleted_at` 非空的行程返回 404(如同不存在)。该读取过滤契约归属 `trip-generation` 能力的行程读取范畴,随本变更一并落地。

#### Scenario: 列表排除已软删行程

- **WHEN** 查询某用户的行程列表
- **THEN** 结果不含 `deleted_at` 非空的行程

#### Scenario: 软删行程详情返回 404

- **WHEN** 按 id 查询一个已软删(`deleted_at` 非空)的行程
- **THEN** 系统返回 404

### Requirement: 前端创建行程请求必携会话标识

系统 SHALL 在前端发起行程创建请求时携带所属会话标识（`conversation_id`），与后端「行程必须归属会话」必填约束一致；缺失或不合法时请求应在发出前被拦截，或由后端以 400 拒绝，不创建行程。

#### Scenario: 创建行程携带 conversation_id

- **WHEN** 前端通过规划编排创建行程
- **THEN** 请求体包含必填的 `conversation_id`

#### Scenario: 缺失会话标识时被拦截或拒绝

- **WHEN** 前端在缺失 `conversation_id` 的情况下尝试创建行程
- **THEN** 前端在发出前拦截请求，或后端以 400 拒绝（不创建行程）

### Requirement: 前端行程状态模型对齐两态

系统 SHALL 在前端将行程 `status` 收敛为联合类型 `'PLANNING' | 'GENERATED'`，对齐后端两态模型；状态分组、详情徽标与导航据此呈现，不出现后端未定义的第三态。

#### Scenario: 状态按两态呈现

- **WHEN** 前端读取一个行程的 `status`
- **THEN** 其值为 `PLANNING` 或 `GENERATED`，状态 UI 据此渲染（规划中 / 已生成）

### Requirement: 前端状态流终态判定为 GENERATED

系统 SHALL 在前端订阅行程状态流时以 `GENERATED` 作为终态判定：到达 `GENERATED` 后停止订阅并渲染按天方案，不再以旧状态值判定终态。

#### Scenario: 收到 GENERATED 停止订阅

- **WHEN** 前端状态流推送 `GENERATED`
- **THEN** 前端停止订阅并渲染已生成方案

### Requirement: 我的行程卡片按状态导航至会话

系统 SHALL 在「我的行程」列表将卡片按行程状态分派导航：未完成（`PLANNING`）跳对应会话进入可续聊视图；已完成（`GENERATED`）跳原会话进入只读视图（无输入框、无 AI 入口）。

#### Scenario: 规划中卡片跳续聊

- **WHEN** 用户点击 `status=PLANNING` 的行程卡片
- **THEN** 前端跳转至该行程所属会话的可输入续聊视图

#### Scenario: 已生成卡片跳只读

- **WHEN** 用户点击 `status=GENERATED` 的行程卡片
- **THEN** 前端跳转至该行程所属会话的只读视图（不提供输入与 AI 入口）

### Requirement: 会话视图实时状态呈现

系统 SHALL 在会话视图订阅行程状态流，对 `PLANNING` 状态的行程显示明确的生成中指示（而非空白或仅静态徽章），并在状态到达终态（`GENERATED`）后自动更新视图，无需用户手动刷新。生成失败**不通过 `status` 终态表达**，而由会话中的 `GENERATION_FAILED` 消息驱动失败呈现。

本需求只约束订阅时机与状态判定；生成中的界面形态（阶段清单、进度条、可离开说明）由 `conversation-flow-ui` 的「生成进度呈现」定义，失败态的退出由 `conversation-flow-ui` 的「生成失败退出生成态」定义。

#### Scenario: 生成中打开会话显示加载态

- **WHEN** 客户端打开 `status=PLANNING` 行程所属的会话
- **THEN** 系统显示生成中指示（如进度卡或 spinner），而非空白或仅静态徽章

#### Scenario: 收到终态后自动渲染行程

- **WHEN** 状态流推送 `GENERATED`
- **THEN** 系统停止订阅并自动渲染 days，不要求用户刷新

#### Scenario: 生成失败呈现失败态

- **WHEN** 行程处于 `PLANNING` 且其所属会话存在 `type=GENERATION_FAILED` 的消息
- **THEN** 系统不将失败翻为 `status` 终态，失败信息由该消息承载并据以呈现失败态
