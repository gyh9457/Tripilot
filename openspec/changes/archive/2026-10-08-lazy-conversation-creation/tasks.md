## 1. 后端会话摘要与创建幂等

- [x] 1.1 在会话仓储、用例和路由测试中先覆盖 `has_user_message`：空会话、仅助手消息、首条用户消息、显式重命名、标题恰为「新对话」、创建与重命名响应及软删过滤；运行对应 pytest，确认新增断言先失败。
- [x] 1.2 在会话列表摘要中返回必填 `has_user_message`，依据首条用户消息记录是否存在计算；运行 `backend/tests/integration/test_conversation_repository.py` 与 `backend/tests/e2e/test_conversation_routes.py`，确认各场景通过且旧标题行为不变。
- [x] 1.3 为创建接口先添加测试：未传客户端标识的旧行为、同标识顺序／并发重试、同时提交标识与 `trip_id` 被拒绝、跨用户复用；运行对应 pytest，确认新增断言先失败。
- [x] 1.4 为 `POST /conversations` 增加可选 `client_conversation_id` 与同用户幂等返回，并处理并发主键冲突；运行 `backend/tests/integration/test_conversation_use_cases.py` 和 `backend/tests/e2e/test_conversation_routes.py`，确认同一次创建只留一条会话且越权请求不泄露内容。

## 2. 首次发送与会话身份

- [x] 2.1 在 `frontend/src/__tests__/components/conversation-input.test.tsx`、`frontend/src/__tests__/lib/requirement-adapter.test.ts` 和 API 测试中先覆盖：打开首页不创建、首条发送才创建、成功后进入会话地址、创建响应丢失后重试、轮次失败后用同一会话及消息 ID 重试、离开后重新打开首页不复用旧会话；运行定向 Vitest，确认新增断言先失败。
- [x] 2.2 将新对话改为提交时才创建，移除旧 `pending_conversation_id` 复用；在草稿存活期间固定会话 ID 和创建 Promise，并保留失败轮次的原文与消息 ID；运行上述定向 Vitest，确认首次提交与重试只归属一个会话。
- [x] 2.3 首轮成功后刷新侧栏并切到会话地址，后续轮次成功后同步更新列表标题和时间；测试刷新、切换会话、直接打开历史空会话及晚到请求不会把新消息写入旧会话，运行会话组件与路由测试确认通过。

## 3. 侧栏列表与按钮状态

- [x] 3.1 在 `frontend/src/__tests__/components/app-sidebar.test.tsx` 中先覆盖列表过滤和按钮状态：本地空草稿、历史空会话、有消息会话、重命名空会话、标题为「新对话」的有消息会话、加载中、连续点击；运行定向 Vitest，确认新增断言先失败。
- [x] 3.2 侧栏保留完整摘要用于当前状态判定，只渲染有用户消息的会话；当前摘要不可用时读取当前会话详情，并防止过期列表响应覆盖新状态；运行侧栏测试，确认历史空会话隐藏且按钮不依赖标题。
- [x] 3.3 将「＋ 新建会话」改为导航到空白草稿，在当前空会话或切换期间禁用；运行侧栏、AppShell 和会话路由测试，确认不会因连续点击创建空会话。

## 4. 集成验证

- [x] 4.1 运行后端会话相关 unit、integration、e2e 测试及前端会话／侧栏测试；手动或自动走通“打开首页不建会话 → 首次发送入列表 → 新建回到空白草稿 → 返回旧会话续聊”与失败重试路径，记录实际结果。
- [x] 4.2 运行 `cd backend && uv run pytest`、`cd backend && uv run basedpyright`、`cd frontend && npm test`、`cd frontend && npm run lint`、`cd frontend && npx tsc --noEmit`，并对本变更新增失败与既有失败分别记录；修复本变更引入的问题。
- [x] 4.3 逐项核对三个 capability 的场景，运行 `openspec validate lazy-conversation-creation` 与 `git diff --check`；检查 diff 时区分先前归档的语义进度文档与本变更，等待用户同意后再考虑提交。

## 5. 生成完成后的侧栏同步

- [x] 5.1 复现 `GENERATED` 终态后侧栏未刷新；在终态回调中刷新摘要，并验证列表项可由 `trip_status` 显示「已生成行程」。
- [x] 5.2 复现失败后重试成功仍显示旧失败气泡；服务端接受重试时隐藏旧气泡，并验证成功后不再出现。

## 验证记录（2026-10-08）

- 后端：借用现有 Python 3.14 虚拟环境运行全量 `pytest`，260 passed；新增会话路由断言后定向复跑，16 passed。
- 前端：全量 `npm test`，136 passed；按钮返回路径修正后定向复跑，13 passed。
- 本变更涉及的后端文件使用 `basedpyright` 单独检查，0 errors；全库检查仍有 29 个既有测试类型错误。
- `npm run lint` 有 37 errors，集中在既有 assistant-ui 和 conversation-input 规则；本次新增的侧栏、适配器及测试文件定向 ESLint 通过。`npx tsc --noEmit` 的 5 个错误位于未改动文件或缺少生成类型。
- `openspec validate lazy-conversation-creation` 与 `git diff --check` 通过。当前工作区的语义进度归档属于前序请求，未提交。
