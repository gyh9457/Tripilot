# trip-generation Specification

## ADDED Requirements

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
