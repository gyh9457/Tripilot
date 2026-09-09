# trip-generation Specification Deltas

## ADDED Requirements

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

## REMOVED Requirements

### Requirement: 详情页实时状态呈现

**Reason**: 行程详情页（`/trips/[id]`）已下线，行程视图收敛至会话；该要求描述的呈现位置不再存在，其「行程详情页」措辞会误导实现者去找已删除的路由。

**Migration**: 状态流的订阅时机、终态自动更新与「失败不由 `status` 表达」的要求迁移至本 capability 的「会话视图实时状态呈现」；生成中的界面形态与失败态切换由 `conversation-flow-ui` 承载。
