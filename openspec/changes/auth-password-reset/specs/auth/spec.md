# auth Specification

## Purpose

为已注册用户提供自助密码找回与重置能力，覆盖「申请重置 → 邮箱收重置链接 → 重置密码并吊销既有会话」，与既有 register / login / refresh / logout 共同构成完整认证闭环。该能力不引入注册邮箱验证、OAuth 或登录态改密码。

## ADDED Requirements

### Requirement: 密码找回与重置

应用应当为已注册用户提供自助找回并重置密码的闭环：用户在 `/auth/forgot-password` 提交邮箱后，系统生成无状态签名重置令牌并通过邮件发送重置链接（开发期可经日志投递）；用户凭有效令牌在 `/reset-password` 提交新密码后，系统更新密码哈希并吊销该用户全部既有会话。登录页应当提供通往该流程的入口，重置成功应当引导回登录页。该流程不得泄露账号是否存在，且 `/forgot-password` 与 `/reset-password` 不得要求已登录状态即可访问。

#### Scenario: 申请重置并发送链接

- **WHEN** 已注册用户提交其注册邮箱至 `/auth/forgot-password`
- **THEN** 系统生成签名重置令牌（type 为 `reset`、TTL 30 分钟）并通过 `EmailSender` 将重置链接投递至该邮箱

#### Scenario: 防邮箱枚举

- **WHEN** 任意邮箱（无论是否已注册）提交至 `/auth/forgot-password`
- **THEN** 接口均返回成功并呈现通用提示（如「若该邮箱已注册，重置链接已发送」），不区分账号是否存在、不暴露邮箱是否已注册

#### Scenario: 执行重置改密

- **WHEN** 用户凭有效重置令牌提交满足 `min_length=8` 的新密码
- **THEN** 系统校验令牌（type、过期、用户存在）后更新该用户的密码哈希

#### Scenario: 重置后吊销既有会话

- **WHEN** 重置密码成功
- **THEN** 该用户的 `token_version` 自增，其全部既有 access / refresh 令牌立即失效，使用旧令牌访问被拒绝

#### Scenario: 无效令牌被拒并引导重申请

- **WHEN** 用户提交过期、非法或 type 不符的重置令牌
- **THEN** 系统拒绝重置并返回错误提示（如「链接已过期」/「链接无效」），并引导用户重新申请

#### Scenario: 直接访问无令牌引导去申请

- **WHEN** 未携带令牌直接访问 `/reset-password`
- **THEN** 页面显示错误并引导用户前往 `/forgot-password` 申请

#### Scenario: 登录页提供忘记密码入口

- **WHEN** 用户处于登录页
- **THEN** 提供「忘记密码？」链接指向 `/forgot-password`

#### Scenario: 重置成功引导回登录

- **WHEN** 用户在 `/reset-password` 重置成功
- **THEN** 系统引导其返回登录页

#### Scenario: 重置流程页面为公开页

- **WHEN** 未登录用户访问 `/forgot-password` 或 `/reset-password`
- **THEN** 页面正常可访问，不因未登录而重定向至登录页
