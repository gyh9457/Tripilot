# end-to-end-observability Specification

## ADDED Requirements

### Requirement: 安全记录会话上下文使用情况

系统应当在需求解析与行程生成相关 trace 中记录是否使用历史、纳入的消息数量、是否包含当前行程、是否裁剪及安全的上下文长度统计。span、event 与新增日志不得包含 Prompt、会话正文、完整行程、工具结果、邮箱、JWT、Cookie 或用户身份信息。新增统计不得破坏现有 trace 传播与生成阶段观测。

#### Scenario: 使用已裁剪的会话上下文

- **WHEN** 行程生成使用了超过预算的会话历史
- **THEN** trace 可见历史已使用、消息数量和裁剪状态，但不可见历史正文

#### Scenario: 基于已有行程修改

- **WHEN** 生成使用当前 Trip 作为基线
- **THEN** trace 可见包含当前行程的布尔统计，但不可见方案内容

#### Scenario: 敏感信息保护

- **WHEN** 用户输入、历史或工具结果含邮箱、JWT 或 Cookie
- **THEN** 新增 span 属性、事件与日志均不包含这些内容
