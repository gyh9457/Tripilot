## MODIFIED Requirements

### Requirement: 本人操作状态可恢复查询

认证用户应当能够通过 `GET /operations/{operation_id}` 查询本人操作的 `operation_id`、`state` 及适用的 `trip_id`、`run_id`、安全 `error`。state应当分别使用reserved、dispatch_pending、queued、running、suspect、cancel_requested及succeeded、failed、timed_out、interrupted、cancelled表示预约、派发等待、排队、执行、异常待确认、正在停止和成功、失败、超时、中断、已停止终态；不得将其混入Trip两态。无权访问或不存在的操作应当返回404，不泄露他人活动。恢复查询不得重新执行原操作。

#### Scenario: 原接纳响应丢失

- **WHEN** 用户以已有标识查询结果未知的操作
- **THEN** 返回该操作真实状态和可用的所属运行信息，不创建任务，客户端可继续读取或重放原响应

#### Scenario: 越权查询

- **WHEN** 用户查询不属于自己的操作
- **THEN** 返回404，不提供他人操作结果或活动数量

#### Scenario: 恢复取消中的解析操作

- **WHEN** 尚无关联行程的会话正在处理或停止需求，用户重新进入
- **THEN** 会话详情提供本人 active_operation_id，无活动操作时为 null，客户端据此只读查询真实状态，不重新提交解析

#### Scenario: 取消确认恢复

- **WHEN** 用户查询 cancel_requested 或 cancelled 的本人操作
- **THEN** 分别返回正在停止或已停止的真实状态，取消终态带 operation_cancelled 安全原因，不被当作处理中重放
