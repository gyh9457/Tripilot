# Tasks: auth-password-reset

实现「密码找回与重置」认证闭环。改动横跨后端（域/基础设施/应用/表现）+ 前端（页面/表单/api），以及一条 Alembic 迁移。按 proposal / specs / design 落地；`openspec validate` 与 `archive` 属收尾流程，不在本任务清单内。

## 1. 数据模型与迁移（D3 列）

- [ ] 1.1 `backend/src/domain/entities/user.py`：`User` 加字段 `token_version: int = 0`。
- [ ] 1.2 `backend/src/infrastructure/persistence/models.py`：`UserModel` 加 `token_version = sa.Column(sa.Integer(), nullable=False, server_default="0")`。
- [ ] 1.3 `backend/src/infrastructure/persistence/user_repository.py`：`_to_model` / `_to_domain` 映射 `token_version`。
- [ ] 1.4 新增 `backend/src/migrations/versions/<rev>_add_user_token_version.py`：手工编写 `upgrade()` 加列、`downgrade()` 删列（参考 `e5f6a7b8c9d0_conversation_item_actions.py`）；`down_revision` 指向当前最新迁移（编写时以 `ls migrations/versions` 实际最新 revision 为准，本文撰写时为 `e5f6a7b8c9d0`）。本地执行 `alembic upgrade head` 确认。

## 2. JWT 令牌服务（D1 重置令牌 + D3 claims）

- [ ] 2.1 `backend/src/domain/interfaces/auth.py`：`TokenService` 协议增 `create_password_reset_token(user_id, minutes=30)`、`decode_password_reset_token(token) -> UUID`、`decode_access_token(token) -> tuple[UUID, int]`、`decode_refresh_token(token) -> tuple[UUID, int]`；原 `create_access_token` / `create_refresh_token` 签名增 `token_version: int` 入参（协议同步改）；**移除协议中的 `decode` 项**。
- [ ] 2.2 `backend/src/infrastructure/auth/jwt.py`：
  - `create_access_token` / `create_refresh_token` 接收 `token_version` 并写入 claims（`"token_version": token_version`）。
  - 新增 `create_password_reset_token`（claims `type="reset"`）、`decode_password_reset_token`（校验 `type=="reset"` 否则 `InvalidTokenError`；**过期保留 `jwt.ExpiredSignatureError` 不转 `InvalidTokenError`**）、`decode_access_token`（校验 `type=="access"`）、`decode_refresh_token`（校验 `type=="refresh"`），均返回 `(UUID, int)` 或 `UUID`。
  - 替换 `_decode_uid` 内**唯一的** `decode` 调用（auth_use_cases.py:58）；将 `_decode_uid` 拆为 `decode_refresh_token` / `decode_access_token` 直连 `refresh` / `get_user_from_token`，**删除 `_decode_uid` 死代码**；实现前 `grep "token_service.decode\|_decode_uid"` 确认引用归零后删除 `decode`（jwt.py:33）与 Protocol 项（interfaces/auth.py:16）。
- [ ] 2.3 `backend/src/application/use_cases/auth_use_cases.py`：`login` / `refresh` 签发时传入 `user.token_version`。

## 3. 邮件端口与 Console 实现（D2）

- [ ] 3.1 `backend/src/domain/interfaces/email.py`（新增）：`class EmailSender(Protocol): def send_reset_link(self, email: str, link: str) -> None: ...`。
- [ ] 3.2 `backend/src/infrastructure/email/console_email.py`（新增）：`ConsoleEmailSender` 实现 `EmailSender`，`send_reset_link` 用 `logging` 打印重置链接。
- [ ] 3.3 `backend/src/infrastructure/config.py`：`Settings` 加 `frontend_url: str = "https://localhost:3000"`（项目本地前端为 mkcert https，默认须 https 否则重置链接本地不可达；生产由 env 覆盖）。

## 4. 后端用例 / 路由 / DI（D3 校验 + D4）

- [ ] 4.1 `backend/src/application/use_cases/auth_use_cases.py`：
  - 构造加 `email_sender: EmailSender`（DI 注入）。
  - `request_password_reset(email)`：查用户，仅存在时才 `create_password_reset_token` + `email_sender.send_reset_link`；任意邮箱不报错（防枚举）。
  - `reset_password(token, new_password)`：`decode_password_reset_token` → 查用户（不存在抛错）→ `hashed_password = hasher.hash(new_password)` → `token_version += 1` → `save`；不签发新令牌。
  - `refresh`：改用 `decode_refresh_token` 取 `(user_id, tv)`，补 `get_by_id` 并比对 `token_version != tv` → `InvalidCredentialsError`。
  - `get_user_from_token`：改用 `decode_access_token` 取 `(user_id, tv)`，查用户并比对 `token_version` 不一致即拒。
- [ ] 4.2 `backend/src/presentation/schemas/auth.py`：新增 `ForgotPasswordRequest(email: EmailStr)`、`ResetPasswordRequest(token: str, password: str = Field(min_length=8))`。
- [ ] 4.3 `backend/src/presentation/routes/auth.py`：新增 `POST /auth/forgot-password`、`POST /auth/reset-password`，均不挂 `get_current_user`；`reset_password` 错误分支：**路由捕获 `jwt.ExpiredSignatureError` → 400「链接已过期」；捕获 `InvalidTokenError`（type 错/篡改）→ 400「链接无效」**；用户不存在 → 400/404。
- [ ] 4.4 `backend/src/presentation/dependencies.py`：新增 `get_email_sender() -> EmailSender` 返回 `ConsoleEmailSender`；`get_auth_use_cases` 注入 `email_sender: EmailSender = Depends(get_email_sender)`。

## 5. 前端页面与入口（D5）

- [ ] 5.1 `frontend/src/lib/api.ts`：`api.auth` 新增 `forgotPassword(email)`、`resetPassword(token, password)`。
- [ ] 5.2 `frontend/src/app/forgot-password/page.tsx`（新增）：公开页（不包 AuthGuard，镜像 `/login`），渲染 `ForgotPasswordForm`；提交成功显示通用提示「若该邮箱已注册，重置链接已发送」。
- [ ] 5.3 `frontend/src/components/auth/forgot-password-form.tsx`（新增）：复用 `Card`/`Input`/`Button`/`Label`，对齐 `login-form.tsx`。
- [ ] 5.4 `frontend/src/app/reset-password/page.tsx`（新增）：公开页；`useSearchParams` 取 `token`，**`useSearchParams` 须包在 `<Suspense>` 边界内（Next 16 静态预渲染要求），参考 `conversations/[id]/page.tsx:24-25`**；`token` 缺失则显示错误并引导去 `/forgot-password`；渲染 `ResetPasswordForm`；成功 `router.push('/login')`；令牌无效/过期显示错误并引导重新申请。
- [ ] 5.5 `frontend/src/components/auth/reset-password-form.tsx`（新增）：复用原语；**前端先校验两值一致再提交**；调 `resetPassword` 处理成功/错误态。
- [ ] 5.6 `frontend/src/components/auth/login-form.tsx`：底部加「忘记密码？」链接 → `/forgot-password`。

## 6. 测试与校验

- [ ] 6.1 后端单测（pytest）：`request_password_reset` 枚举防护（任意邮箱不报错、仅存在用户才发信）；`reset_password` 正常 / 令牌过期 / type 错 / 用户不存在；`JWTTokenService` 往返 / 过期（须抛 `ExpiredSignatureError`）/ type 错（抛 `InvalidTokenError`）；`token_version` 吊销（reset 后旧 refresh 被拒）。
- [ ] 6.2 后端路由（FastAPI `TestClient`）：forgot 恒 200；reset 坏 token → 400、过期（`ExpiredSignatureError`）→ 400「链接已过期」、非法（`InvalidTokenError`）→ 400「链接无效」、用户不存在 → 400/404。
- [ ] 6.3 前端：`forgot-password-form.test.tsx` / `reset-password-form.test.tsx` 验证提交与提示（本沙箱 jsdom 跑不了，用户在本地跑）；`npx tsc --noEmit` 通过。
- [ ] 6.4 本地手动冒烟：注册用户 → `/forgot-password` 提交 → 服务端日志取链接（https）→ `/reset-password?token=...` 改密 → 新密码登录成功、旧密码失效；旧 refresh 调 `/auth/refresh` 返回 401。
