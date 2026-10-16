## MODIFIED Requirements

### Requirement: 实时状态流

系统应当通过现有行程状态流端点，向已认证且拥有该行程的客户端推送既有 `status`、`progress` 事件及独立的 `activity` 事件。`status` 中的 `PLANNING` / `GENERATED` 与 `failed` 语义保持兼容；生成失败时 Trip 仍为 `PLANNING`，失败详情由所属会话的 `GENERATION_FAILED` 消息承载。`activity` 遵循 `planning-activity` 的公开协议，不改变既有无内容 `progress` 协议及其序号；只向当前运行的订阅者交付已记录的活动通知，完整历史通过只读查询恢复。流在生成完成或失败后收尾，客户端仅在完整行程通过校验并持久化后获取并展示完整 Trip。

#### Scenario: 订阅生成中的行程

- **WHEN** 客户端连接一个 `status=PLANNING` 的行程的状态流
- **THEN** 客户端立即收到当前状态与有效期内的最近进度，并持续收到后续事件

#### Scenario: 到达终态后关闭

- **WHEN** 行程状态变为 `GENERATED`
- **THEN** 系统推送终态事件后关闭连接，客户端随后获取完整 Trip

#### Scenario: 生成失败后关闭

- **WHEN** 生成失败或超时并完成失败回流
- **THEN** 系统推送失败收尾事件并关闭连接，Trip 保持 `PLANNING`；显式取消遵循既有取消状态契约，不冒充失败或生成成功

#### Scenario: 已终态的行程

- **WHEN** 客户端连接一个已处于 `GENERATED` 的行程的状态流
- **THEN** 系统立即推送当前终态事件并关闭连接

#### Scenario: 订阅权限

- **WHEN** 未认证或非行程所有者请求状态流
- **THEN** 系统沿用既有 401 或 404 拒绝规则，不泄露进度快照

#### Scenario: 活动通知与持久化历史一致

- **WHEN** 当前运行新增一条活动并通过状态流通知
- **THEN** 所属用户可通过活动历史查询取得同一运行、序号及内容的记录；未记录成功的活动不得作为可恢复通知发布

#### Scenario: 旧客户端兼容

- **WHEN** 客户端仅识别 status 和 progress
- **THEN** 原有生成状态、阶段进度和终态收尾保持可用，不要求其处理 activity

#### Scenario: 已终态回看活动

- **WHEN** 用户查看已结束运行的过程
- **THEN** 通过只读历史查询取得已记录活动和运行状态，不要求状态流保持打开，也不重新执行规划
