## Purpose

Trip generation runs in the background so users are not blocked waiting for the LLM, with live status pushed to the client.

## ADDED Requirements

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
