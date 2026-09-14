# auth-password-reset

> 补全认证闭环：为已注册用户提供「忘记密码 → 邮箱收重置链接 → 重置密码」的自助流程。
> 当前后端仅有 register/login/refresh/logout，`User` 实体与 `UserModel` 均无重置/吊销字段，且**全站无任何邮件发送能力**。本变更从零补齐该闭环，并支持重置后真正吊销既有会话。

## 概述

新增密码找回与重置能力，覆盖：

1. **申请重置**：用户在 `/forgot-password` 提交邮箱 → 后端生成**无状态签名重置令牌**，通过邮件把重置链接发给用户（开发期默认打印到日志）。
2. **执行重置**：用户打开 `/reset-password?token=...` → 提交新密码 → 后端校验令牌、更新密码哈希，并**吊销该用户所有既有会话**。
3. **入口串联**：登录页增加「忘记密码？」链接指向 `/forgot-password`；重置成功后引导回登录页。

不引入账号验证（注册时 verify email）、不改登录态改密码（需旧密码）、不引入 OAuth。

## Why

- 当前用户一旦忘记密码**无任何自助恢复手段**，只能联系管理员手动改库——SaaS 上线不可接受。
- 密码找回是认证闭环的标准组成，与既有 register/login/refresh/logout 共同构成完整认证能力。
- 现有架构已为扩展留好口子：`TokenService`/`PasswordHasher` 都是 Protocol 端口，reset token 可复用同一套 JWT 机制；`UserRepository` 已有 `get_by_id`/`get_by_email`/`save`。

## 决策点（均已确认）

### D1. 重置令牌机制（已定：无状态签名 JWT）

- `JWTTokenService` 新增 `create_password_reset_token(user_id, minutes=30)` 与 `decode_password_reset_token(token) -> UUID`（校验 `type == "reset"`）。
- 重置令牌为无状态、可于 30min 内重复使用；因重置成功即改密 + 吊销全部会话（D3），重复使用仅会再次改密，本范围接受。如需严格单次使用，未来加 `password_reset_token` 列（不在本变更）。
- 不再声称「零迁移」——迁移由 D3 引入。

### D2. 邮件发送（已定：Port + 开发期 Console 实现）

- 新增 `EmailSender` Protocol（方法 `send_reset_link(email, link)`），默认实现 `ConsoleEmailSender` 把重置链接用 `logging` 打印到服务端日志（零基础设施、本地可端到端演示）。
- 生产实现 `SmtpEmailSender`（aiosmtplib）**列为未来 adapter，本变更不做**（留好端口即可）。
- 重置链接拼接用 `Settings.frontend_url`（默认 `http://localhost:3000`）：`${frontend_url}/reset-password?token=${token}`。

### D3. 会话吊销（已定：token_version 列，需 Alembic）

- 选 **② token_version 列**：`users` 表加 `token_version`（int，默认 0，NOT NULL）。
- 机制：`create_access_token` / `create_refresh_token` 把 `token_version` 写入 claims；`get_user_from_token`（get_current_user 链路，本就查用户）与 `refresh`（原不查用户，需补查）在解码后取用户并比对 `token_version`，不一致即拒绝（401 → 前端跳登录）；`reset_password` 成功时 `user.token_version += 1` 并 `save`。
- 代价：需 Alembic 迁移；`refresh` 与 `get_user_from_token` 各多一次用户查询（`get_user_from_token` 本就查询，增量仅 `refresh`）。
- 效果：重置密码后所有既有 access / refresh token 立即失效，实现真正吊销。

## What Changes

### 后端（`backend/src`）

- `domain/entities/user.py`：`User` 加 `token_version: int = 0`。
- `infrastructure/persistence/models.py`：`UserModel` 加 `token_version` 列（默认 0）。
- `infrastructure/persistence/user_repository.py`：`_to_model` / `_to_domain` 映射 `token_version`。
- `migrations/versions/<rev>_add_user_token_version.py`（**新增**）：`users` 加列（autogenerate 后人工核对）。
- `domain/interfaces/auth.py`：`TokenService` 加 `create_password_reset_token` / `decode_password_reset_token`（或扩展 `decode` 返回含 `type`/`token_version` 的 payload，调用方据此校验）。
- `infrastructure/auth/jwt.py`：实现上两项；access / refresh claims 嵌入 `token_version`；`decode` / `decode_password_reset_token` 校验 `type`。
- `application/use_cases/auth_use_cases.py`：构造加 `email_sender: EmailSender`；新增
  - `request_password_reset(email)`：查用户，**仅当存在时才生成 reset token 并调 `EmailSender.send_reset_link`**（防资源浪费；任意邮箱均不报错，防枚举）；
  - `reset_password(token, new_password)`：解码校验（`type` / 过期 / 用户存在）→ 更新 `hashed_password` → **`token_version += 1`** → `users.save`；
  - `refresh` 与 `get_user_from_token`：补 `token_version` 比对（不一致抛 `InvalidCredentialsError`）。
- `presentation/schemas/auth.py`：新增 `ForgotPasswordRequest`（`email: EmailStr`）、`ResetPasswordRequest`（`token: str`、`password: str = Field(min_length=8)`，复用注册规则）。
- `presentation/routes/auth.py`：新增 `POST /auth/forgot-password`、`POST /auth/reset-password`（均**公开**，不挂 `get_current_user`）。
- `presentation/dependencies.py`：`get_email_sender()` 返回 `ConsoleEmailSender`；`get_auth_use_cases` 注入 `email_sender`。
- `infrastructure/config.py`：`Settings` 加 `frontend_url: str = "http://localhost:3000"`。
- `domain/interfaces/email.py`（**新增**）：`EmailSender` Protocol。
- `infrastructure/email/console_email.py`（**新增**）：`ConsoleEmailSender`，`logging` 打印重置链接。

### 前端（`frontend/src`）

- `lib/api.ts`：`api.auth` 新增 `forgotPassword(email)`、`resetPassword(token, password)`。
- `app/forgot-password/page.tsx`（**新增**）：**公开页（不包 AuthGuard，镜像 `/login` 的公开模式）**，提交邮箱 → 调 `forgotPassword` → 成功显示通用提示「若该邮箱已注册，重置链接已发送」。
- `app/reset-password/page.tsx`（**新增**）：**公开页**；从 query 取 `token`，**token 缺失时显示错误并引导去 `/forgot-password`**；密码 + 确认输入，**前端先校验两值一致再提交**；调 `resetPassword` → 成功跳 `/login`；令牌无效 / 过期显示错误并引导重新申请。
- `components/auth/forgot-password-form.tsx`、`reset-password-form.tsx`（**新增**）：表单复用 `Card` / `Input` / `Button` / `Label`，对齐 `login-form.tsx`。
- `components/auth/login-form.tsx`：底部加「忘记密码？」链接 → `/forgot-password`。

### 测试与配置

- 后端单测：`request_password_reset`（枚举防护：任意邮箱 200、仅存在用户才生成+发送）；`reset_password`（正常 / 令牌过期 / `type` 错 / 用户不存在）；`JWTTokenService.create_password_reset_token` + `decode_password_reset_token` 往返 / 过期 / `type` 错；`token_version` 吊销（reset 后旧 refresh 被拒）。
- 后端路由测试（FastAPI `TestClient`）：forgot 恒 200；reset 坏 token → 400、过期 → 400「链接已过期」、非法 → 400「链接无效」、用户不存在 → 400/404。
- 前端：新增 `forgot-password-form.test.tsx` / `reset-password-form.test.tsx`（本环境 jsdom 跑不了，用户本地跑）。
- 配置：`.env` 补 `FRONTEND_URL`；无新强依赖（Console 实现零依赖）。

## 影响面（Impact）

- **新增 capability**：`openspec/specs/auth/spec.md`（ADDED），含 Requirement「密码找回与重置」+ 防枚举场景。
- **需 Alembic 迁移**：`users` 加 `token_version` 列（与 D3 一致；D1 不再声称零迁移）。
- **无破坏现有行为**：register / login / refresh / logout 不变（`refresh` 仅新增 `token_version` 比对，正常流程无感）；登录页仅新增一个链接。
- **后端文件 13 个（3 新增 / 10 改）**：新增 `domain/interfaces/email.py`、`infrastructure/email/console_email.py`、`migrations/versions/<rev>_add_user_token_version.py`；改 `user.py`、`models.py`、`user_repository.py`、`interfaces/auth.py`、`jwt.py`、`auth_use_cases.py`、`schemas/auth.py`、`routes/auth.py`、`dependencies.py`、`config.py`。
- **前端文件 6 个（4 新增 / 2 改）**：新增 `app/forgot-password/page.tsx`、`app/reset-password/page.tsx`、`components/auth/forgot-password-form.tsx`、`components/auth/reset-password-form.tsx`；改 `lib/api.ts`、`components/auth/login-form.tsx`。

## Out of Scope（明确不做）

- 注册时邮箱验证（verify email on register）。
- 登录态改密码（需先验证旧密码）。
- OAuth / 社交登录。
- 重置接口限流 / 账号锁定（已知加固项，后续独立变更）。
- 真实 SMTP 发送（D2 推荐留端口、不做实现）。
- 重置令牌严格单次使用（D1 注明的已知限制）。

## 安全约定（落地时遵循）

- 防邮件枚举：`/forgot-password` 对任意邮箱均返回 200 + 通用提示，不暴露账号是否存在。
- 重置令牌：TTL 30min，仅 `type == "reset"` 可被 `decode` 接受。
- **会话吊销**：reset 成功后 `token_version += 1`，既有 access / refresh token 立即失效（D3）。
- 新密码复用 `min_length=8` 校验（与注册一致）。
- 令牌置于 URL query 的已知泄露面（Referer / 浏览器历史 / 代理日志）：本范围接受短时效 + 单次改密；未来可改服务端 ticket 换 token。
- `/reset-password` 直接访问无 token：显示错误并引导重新申请。

## 验证

- 后端：`pytest` 覆盖 `request_password_reset` / `reset_password` 正常与异常分支 + `token_version` 吊销；路由层 `TestClient` 覆盖 forgot 恒 200、reset 坏/过期/非法 token 的返回码与文案。
- 迁移：本地 `alembic upgrade head` 应用 `token_version` 列。
- 前端：`tsc --noEmit` + 本地组件测试（jsdom 本环境不可用）。
- 手动冒烟：注册用户 → `/forgot-password` 提交邮箱 → 服务端日志拿到链接 → `/reset-password?token=...` 改密 → 用新密码登录成功、旧密码失效；用旧 refresh token 调 `/auth/refresh` 返回 401。
