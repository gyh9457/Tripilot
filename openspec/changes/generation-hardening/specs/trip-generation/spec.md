# trip-generation Specification

## MODIFIED Requirements

### Requirement: 校验失败后带错误原因自我修正

系统 SHALL 在生成结果未通过校验时重新生成，且重新生成时 SHALL 把上一次的具体校验错误一并提供给模型；重试次数 SHALL 有上限（最多 2 次尝试）。重新生成 SHALL 基于上一次生成已采集的上下文（含已执行的工具结果）直接请求模型产出修正结果，不得重新进入工具调用循环（见 `agent-tool-use` 能力的「工具调用在单次生成内闭环」），以避免重复消耗工具轮次与生成耗时。重试成功后行程 `status` 置为 `GENERATED`；重试用尽仍不通过时，系统 SHALL 抛错、行程 `status` 保持 `PLANNING`，并在所属会话写入 `GENERATION_FAILED` 消息（不翻为终态）。

#### Scenario: 重试时携带错误原因

- **WHEN** 上一次生成未通过校验且仍有重试次数
- **THEN** 系统重新生成，请求中包含上一次的具体校验错误，且不再重新进入工具调用循环

#### Scenario: 重试后通过

- **WHEN** 重新生成的结果通过全部校验
- **THEN** 系统采用该结果生成行程，行程 `status` 置为 `GENERATED`

#### Scenario: 重试次数用尽仍不通过

- **WHEN** 生成结果在达到重试上限后仍未通过校验
- **THEN** 系统抛错并使行程 `status` 保持 `PLANNING`，在所属会话写入 `type=GENERATION_FAILED` 的消息并附累计校验错误；不将失败翻为终态
