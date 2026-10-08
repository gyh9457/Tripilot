## ADDED Requirements

### Requirement: 语义进度事件协议

系统应当为每次行程生成提供独立的运行标识，并发布只含 `trip_id`、`run_id`、`stage`、`seq`、`occurred_at` 的进度事件。`stage` 取值为 `queued`、`started`、`gathering_information`、`generating`、`validating`、`enriching`、`saving`、`completed` 或 `failed`；`seq` 在同一运行内严格递增，`occurred_at` 为该阶段实际发生的时间。`completed` 和 `failed` 为终态。事件不得包含用户消息、Prompt、模型输出、工具参数或结果、未经校验的行程及原始异常。

#### Scenario: 正常生成

- **WHEN** 一次生成依次入队、开始处理、生成、校验、完善并保存完整行程
- **THEN** 系统依实际执行点发布相应阶段，成功持久化后才发布 `completed`

#### Scenario: 未调用地图工具

- **WHEN** 生成全程没有实际调用地图工具
- **THEN** 该运行不出现 `gathering_information`

#### Scenario: 工具失败或纯模型降级

- **WHEN** 地图工具调用失败或生成降级为纯模型
- **THEN** 后续阶段反映实际执行路径；仅工具失败或降级本身不得触发 `completed`，最终完成仍以完整校验和持久化成功为准

#### Scenario: 校验失败后重试

- **WHEN** 校验未通过且开始下一次生成尝试
- **THEN** 同一运行可在 `validating` 后再次发布 `generating`，仅全部校验与持久化成功后才发布 `completed`

#### Scenario: 安全的事件内容

- **WHEN** 用户输入或工具结果含敏感信息
- **THEN** 进度事件及为其新增的日志与观测属性只包含安全的阶段、运行、顺序、时间和结果元数据

### Requirement: 最近进度恢复与运行隔离

系统应当在有限有效期内提供每个行程最新运行的最近一次真实进度，供首次订阅、刷新和断线重连恢复。快照与实时事件并发到达、事件重复或乱序时，交付与展示不得倒退；同一行程重跑后，旧运行的迟到事件不得覆盖新运行进度。

#### Scenario: 首次订阅与重连

- **WHEN** 用户在生成途中首次订阅或断线后重连，且最近进度仍在有效期内
- **THEN** 用户收到当前运行的最近真实阶段，并继续接收后续阶段

#### Scenario: 快照与实时事件竞态

- **WHEN** 订阅建立期间同一事件同时出现在快照读取和实时通道中
- **THEN** 用户至多采用一次该事件，进度保持最新阶段

#### Scenario: 重跑后的旧事件

- **WHEN** 新运行已入队，而旧运行的进度或状态事件随后到达
- **THEN** 用户进度仍属于新运行，旧事件不能使其倒退或提前结束

#### Scenario: 终态恢复

- **WHEN** 生成已成功、失败、取消或因超时失败，且用户随后重连
- **THEN** 用户收到相应终态或既有行程状态与失败消息，不再无限等待

## MODIFIED Requirements

### Requirement: 实时状态流

系统应当通过现有行程状态流端点，向已认证且拥有该行程的客户端推送既有 `status` 事件和新增的 `progress` 事件。`status` 中的 `PLANNING` / `GENERATED` 与 `failed` 语义保持兼容；生成失败时 Trip 仍为 `PLANNING`，失败详情由所属会话的 `GENERATION_FAILED` 消息承载。流在生成完成或失败后收尾，客户端仅在完整行程通过校验并持久化后获取并展示完整 Trip。

#### Scenario: 订阅生成中的行程

- **WHEN** 客户端连接一个 `status=PLANNING` 的行程的状态流
- **THEN** 客户端立即收到当前状态与有效期内的最近进度，并持续收到后续事件

#### Scenario: 到达终态后关闭

- **WHEN** 行程状态变为 `GENERATED`
- **THEN** 系统推送终态事件后关闭连接，客户端随后获取完整 Trip

#### Scenario: 生成失败后关闭

- **WHEN** 生成失败、取消或超时并完成失败回流
- **THEN** 系统推送失败收尾事件并关闭连接，Trip 保持 `PLANNING`

#### Scenario: 已终态的行程

- **WHEN** 客户端连接一个已处于 `GENERATED` 的行程的状态流
- **THEN** 系统立即推送当前终态事件并关闭连接

#### Scenario: 订阅权限

- **WHEN** 未认证或非行程所有者请求状态流
- **THEN** 系统沿用既有 401 或 404 拒绝规则，不泄露进度快照

### Requirement: 会话视图实时状态呈现

系统应当在会话视图订阅行程状态流，对 `PLANNING` 状态的行程显示明确的生成中指示（而非空白或仅静态徽章），并在状态到达终态（`GENERATED`）后自动更新视图，无需用户手动刷新。生成失败不通过 `status` 终态表达，而由会话中的 `GENERATION_FAILED` 消息驱动失败呈现。

本需求只约束订阅时机与状态判定；生成中的界面形态由 `conversation-flow-ui` 的「语义生成进度呈现」定义，失败态的退出由 `conversation-flow-ui` 的「生成失败退出生成态」定义。

#### Scenario: 生成中打开会话显示加载态

- **WHEN** 客户端打开 `status=PLANNING` 行程所属的会话
- **THEN** 系统显示生成中指示（如进度卡或 spinner），而非空白或仅静态徽章

#### Scenario: 收到终态后自动渲染行程

- **WHEN** 状态流推送 `GENERATED`
- **THEN** 系统停止订阅并自动渲染完整 days，不要求用户刷新

#### Scenario: 生成失败呈现失败态

- **WHEN** 行程处于 `PLANNING` 且其所属会话存在 `type=GENERATION_FAILED` 的消息
- **THEN** 系统不将失败翻为 `status` 终态，失败信息由该消息承载并据以呈现失败态
