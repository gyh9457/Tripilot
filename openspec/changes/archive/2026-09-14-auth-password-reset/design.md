# 设计说明：认证闭环（密码找回与重置）

本 change 新建 `auth` capability，从零补齐「申请重置 → 邮箱收重置链接 → 重置密码并吊销会话」的闭环。后端当前仅有 register / login / refresh / logout，`User` 实体与 `UserModel` 均无重置/吊销字段，且**全站无邮件基础设施**。设计沿用既有 DDD 端口风格（`TokenService` / `PasswordHasher` 为 Protocol），复用同一套 JWT 机制签发重置令牌。

## 1. Context

- `JWTTokenService`（`infrastructure/auth/jwt.py`）：`create_access_token(user_id, minutes=15)`、`create_refresh_token(user_id, days=7)`、`decode(token) -> UUID`。access/refresh claims 已含 `type` 字段，但 `decode` 只解 `sub`、**不校验 `type`**。
- `AuthUseCases`（`application/use_cases/auth_use_cases.py`）：构造签名 `(users, password_hasher, token_service)`，**无 `email_sender`**；`get_user_from_token` 已查用户（天然校验点），`refresh` **当前不查用户**；两方法均经私有 `_decode_uid`（auth_use_cases.py:56-62）间接调用 `decode`，`decode` 实际**仅 1 个调用点**（`:58`）。
- `get_current_user`（`presentation/dependencies.py:99`）调 `auth.get_user_from_token(token)`，是 access token 的入口。
- `Settings`（`infrastructure/config.py`）无 `frontend_url` 字段。
- 迁移目录 `backend/migrations/versions/`，最新 `down_revision` 为 `e5f6a7b8c9d0`（会话项重命名/软删）。

## 2. Goals

- 提供自助密码找回/重置，无需联系管理员。
- 重置成功后真正吊销该用户全部既有会话（access / refresh）。
- 不泄露账号是否存在（防邮件枚举）。
- 零新增强依赖：开发期邮件经日志投递，真实 SMTP 留作未来 adapter。

## 3. Non-Goals

- 注册邮箱验证、登录态改密码（需旧密码）、OAuth、限流/锁定、真实 SMTP、重置令牌严格单次使用。

## 4. Decisions

### D1. 重置令牌：无状态签名 JWT

- `JWTTokenService.create_password_reset_token(user_id: UUID, minutes: int = 30) -> str`：claims `{"sub": str(user_id), "type": "reset", "exp": ...}`，复用 `ALGORITHM = "HS256"` 与同一 `secret`。
- `decode_password_reset_token(token: str) -> UUID`：`jwt.decode` 后若 `payload.get("type") != "reset"` 抛 `InvalidTokenError`；**过期保留 `jwt.ExpiredSignatureError`（不转 `InvalidTokenError`）**，以便路由区分「链接已过期」与「链接无效」，其余 `JWTError`（篡改/非法）转 `InvalidTokenError`。返回 `UUID(payload["sub"])`。
- 可于 30min 内重复使用；因 reset 成功即改密 + 吊销会话（D3），重复使用仅再次改密，本范围接受。严格单次使用不在本变更（未来加 `password_reset_token` 列）。

### D2. 邮件发送：Port + 开发期 Console 实现

- `domain/interfaces/email.py`（**新增**）：`class EmailSender(Protocol): def send_reset_link(self, email: str, link: str) -> None: ...`（同步方法，Console/SMTP 均可用）。
- `infrastructure/email/console_email.py`（**新增**）：`ConsoleEmailSender` 实现 `EmailSender`，`send_reset_link` 用 `logging` 打印 `Password reset link for {email}: {link}`（零基础设施、本地可端到端演示）。
- `Settings.frontend_url: str = "https://localhost:3000"`（`config.py` 新增；项目本地前端经 mkcert 自签 https，默认须 https 否则重置链接本地不可达）；重置链接 = `f"{settings.frontend_url}/reset-password?token={token}"`。生产由 env 覆盖。
- 生产 `SmtpEmailSender`（aiosmtplib）**列为未来 adapter，本变更不做**；`dependencies.get_email_sender()` 当前返回 `ConsoleEmailSender`。

### D3. 会话吊销：token_version 列

- `User.token_version: int = 0`（`domain/entities/user.py`）；`UserModel.token_version = sa.Column(sa.Integer(), nullable=False, server_default="0")`（`models.py`）；`user_repository._to_model` / `_to_domain` 映射该字段。
- 签发：
  - `create_access_token(user_id, token_version: int, minutes=15)`、`create_refresh_token(user_id, token_version: int, days=7)` 在 claims 增 `"token_version": token_version`。
  - `login` / `refresh` 调用处传入 `user.token_version`。
- 校验：
  - 新增 `decode_access_token(token) -> tuple[UUID, int]`（校验 `type == "access"`）、`decode_refresh_token(token) -> tuple[UUID, int]`（校验 `type == "refresh"`）；`refresh` 流程补 `user = await users.get_by_id(user_id)` 并比对 `user.token_version != tv` → 抛 `InvalidCredentialsError`（401）。
  - `get_user_from_token` 改用 `decode_access_token` 取 `(user_id, tv)`、查用户、比对 `token_version` 不一致即拒。
  - 既有 `decode(token) -> UUID` **实际仅被 `_decode_uid`（auth_use_cases.py:58）一处调用**，`refresh` 与 `get_user_from_token` 均经其间接调用（非直接两处）。重构：将 `_decode_uid` 拆为 `decode_refresh_token` / `decode_access_token` 直连 `refresh` / `get_user_from_token`，**删除 `_decode_uid` 死代码**；`decode`（jwt.py:33）与 Protocol 中对应项（interfaces/auth.py:16）同步删除（实现前先 `grep "token_service.decode\|_decode_uid"` 确认引用归零）。
- 吊销：
  - `reset_password(token, new_password)`：`user_id = decode_password_reset_token(token)` → `user = await users.get_by_id(user_id)`（不存在抛错）→ `user.hashed_password = hasher.hash(new_password)` → `user.token_version += 1` → `await users.save(user)`。不签发新令牌，用户自行重新登录。

### D4. 后端 use case / schema / 路由 / DI

- `AuthUseCases` 构造加 `email_sender: EmailSender`：`request_password_reset(email)` 查用户，**仅当存在才**生成 reset token 并调 `email_sender.send_reset_link`（防枚举：任意邮箱均不报错）；`reset_password` 按 D3 执行。`refresh` / `get_user_from_token` 按 D3 补 `token_version` 校验（经拆分后的类型化解码，不再经 `_decode_uid`）。
- schema（`presentation/schemas/auth.py`）：新增 `ForgotPasswordRequest(email: EmailStr)`、`ResetPasswordRequest(token: str, password: str = Field(min_length=8))`（复用注册规则）。
- 路由（`presentation/routes/auth.py`）：新增 `POST /auth/forgot-password`、`POST /auth/reset-password`，**均不挂 `get_current_user`**（公开）。`reset_password` 错误分支：**捕获 `jwt.ExpiredSignatureError` → 400「链接已过期」；捕获 `InvalidTokenError`（type 错/篡改）→ 400「链接无效」**；用户不存在 → 400/404。
- DI（`presentation/dependencies.py`）：`get_email_sender() -> EmailSender` 返回 `ConsoleEmailSender`；`get_auth_use_cases` 注入 `email_sender: EmailSender = Depends(get_email_sender)`。

### D5. 前端页面与入口

- `api.ts`：`api.auth` 新增 `forgotPassword(email)`、`resetPassword(token, password)`。
- `app/forgot-password/page.tsx`（**新增**）：**公开页（不包 AuthGuard，镜像 `/login`）**，渲染 `ForgotPasswordForm`；提交 → `forgotPassword` → 成功显示通用提示「若该邮箱已注册，重置链接已发送」。
- `app/reset-password/page.tsx`（**新增**）：**公开页**；`useSearchParams` 取 `token`，**`useSearchParams` 须包在 `<Suspense>` 边界内（Next 16 静态预渲染要求），参考 `conversations/[id]/page.tsx:24-25`**；`token` 缺失则显示错误并引导去 `/forgot-password`；渲染 `ResetPasswordForm`；前端先校验两值一致再提交；`resetPassword` 成功 `router.push('/login')`；令牌无效/过期显示错误并引导重新申请。
- `components/auth/forgot-password-form.tsx`、`reset-password-form.tsx`（**新增**）：复用 `Card`/`Input`/`Button`/`Label`，对齐 `login-form.tsx`。
- `components/auth/login-form.tsx`：底部加「忘记密码？」链接 → `/forgot-password`。

## 5. 数据模型与迁移

- `users` 表加 `token_version` 列：`sa.Column(sa.Integer(), nullable=False, server_default="0")`。
- 新增迁移 `migrations/versions/<rev>_add_user_token_version.py`：手工编写 `upgrade()` 加列、`downgrade()` 删列（参考 `e5f6a7b8c9d0_conversation_item_actions.py`）；`down_revision` 指向当前最新 `e5f6a7b8c9d0`（若期间已有新迁移则以实际最新为准）。
- 既有行因 `server_default="0"` 自动得 0，NOT NULL 安全。
- 本地应用：`alembic upgrade head`（或 `uv run alembic upgrade head`）。

## 6. Risks

- **`refresh` 增量查询**：`refresh` 原不查用户，D3 后每刷新多一次 `get_by_id` 查库（正常刷新频次低，可接受）；`get_user_from_token` 本就查，无增量。
- **`decode` 与 `_decode_uid` 删除**：类型化解码替换后，原 `decode`（jwt.py:33 + Protocol interfaces/auth.py:16）与 `_decode_uid`（auth_use_cases.py:56）均成死代码；实现前 `grep "token_service.decode\|_decode_uid"` 确认引用归零后删除，避免破坏调用方。
- **迁移顺序**：`down_revision` 须指向真实最新，避免 alembic 链路断裂（生成后人工核对）。
- **邮件伪造/泄露**：重置链接经 URL query，存在 Referer/历史泄露面；本范围接受短时效（30min）+ 单次改密，未来可改服务端 ticket。
- **`frontend_url` 默认 localhost**：生产须由 env 覆盖，否则链接指向本地。
- **前端 `useSearchParams` 需 Suspense**：`reset-password/page.tsx` 用 `useSearchParams` 取 token，须在 `<Suspense>` 边界内渲染（Next 16 静态预渲染要求），否则构建报错；参考 `conversations/[id]/page.tsx:24-25`。

## 7. 测试策略

- 后端单测（pytest）：`request_password_reset` 枚举防护（任意邮箱不报错、仅存在用户才发信）；`reset_password` 正常 / 令牌过期 / type 错 / 用户不存在；`JWTTokenService` 往返 / 过期 / type 错（过期须抛 `ExpiredSignatureError`、其余 `InvalidTokenError`）；`token_version` 吊销（reset 后旧 refresh 被拒）。
- 后端路由（FastAPI `TestClient`）：forgot 恒 200；reset 坏 token → 400、过期（`ExpiredSignatureError`）→ 400「链接已过期」、非法（`InvalidTokenError`）→ 400「链接无效」、用户不存在 → 400/404。
- 前端：`forgot-password-form.test.tsx` / `reset-password-form.test.tsx` 验证提交与提示（**本沙箱 jsdom 跑不了**，用户在本地跑）；以 `npx tsc --noEmit` + 静态核对替代组件回归。
- 手动冒烟（用户本地）：注册用户 → `/forgot-password` 提交 → 服务端日志取链接（https）→ `/reset-password?token=...` 改密 → 新密码登录成功、旧密码失效；旧 refresh 调 `/auth/refresh` 返回 401。

## 8. 验收对齐

- `/auth/forgot-password` 任意邮箱返回 200 + 通用提示，服务端日志出现重置链接。
- `/auth/reset-password` 凭有效 token 改密成功；旧 access/refresh 立即失效（401）。
- 前端 `/forgot-password`、`/reset-password` 未登录可访问；登录页有「忘记密码？」入口；重置成功回登录。
- 迁移应用后 `users.token_version` 默认 0，无 NULL 行。
