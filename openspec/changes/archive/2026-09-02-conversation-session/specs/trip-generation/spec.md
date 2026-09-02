# trip-generation Specification

## MODIFIED Requirements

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

## ADDED Requirements

### Requirement: 行程详情包含所属会话标识

系统 SHALL 在行程详情响应中包含其所属会话标识(`conversation_id`,若存在),使调用方能够据此在会话上下文中呈现行程。

#### Scenario: 返回行程所属会话

- **WHEN** 请求一个已归属会话的行程详情
- **THEN** 响应中包含其 `conversation_id`

#### Scenario: 无归属行程不含会话标识

- **WHEN** 请求一个未关联会话的行程详情
- **THEN** 响应中 `conversation_id` 为空或省略
