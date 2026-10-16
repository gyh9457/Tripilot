## ADDED Requirements

### Requirement: 取消结果通过状态流与持久化查询恢复

状态事件应当支持 operation_state，区分 cancel_requested、cancelled 与已有成功及失败状态。取消确认不得伪装为 GENERATED 或 failed=true，不得写入 GENERATION_FAILED 消息。临时通知丢失时应当通过操作查询恢复内部取消结果。事件应当按运行身份隔离，旧运行的迟到进度不得覆盖后续运行。普通断流、离开页面和重连仍不得主动取消后台工作。

#### Scenario: 取消通知丢失

- **WHEN** 取消已持久化完成但状态通知丢失
- **THEN** 客户端读取操作恢复内部终态，界面维持已结束输出的状态，重新进入不得新增取消提示或恢复原运行的生成动画

#### Scenario: 旧进度迟到

- **WHEN** 已取消运行的进度晚于新运行到达
- **THEN** 该事件不能恢复旧进度或替换新运行状态
