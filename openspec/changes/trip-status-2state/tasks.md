# Tasks: trip-status-2state

> 实施任务清单。每条任务须含「如何验证完成」。完成判据以代码与 `openspec/specs/` 为准，不以本清单勾选为准（漏勾常态）。

## 1. 数据迁移（基础设施层）

- [ ] 1.1 新增 alembic 迁移 `c3d4e5f6a7b8_trip_status_2state_and_soft_delete.py`，`down_revision=b2c3d4e5f6a7`：先 `ALTER TABLE trips ADD COLUMN deleted_at TIMESTAMP NULL`、再 `UPDATE trips SET status='planning' WHERE status IN ('generating','failed')`、再 `UPDATE trips SET status='generated' WHERE status IN ('draft','confirmed','archived')`；迁移结束时 `SELECT COUNT(*) FROM trips WHERE status NOT IN ('planning','generated','deleted')` 必须为 0。验证：`cd backend && alembic upgrade head && alembic downgrade base && alembic upgrade head` 三步全通，无运行时错误。
- [ ] 1.2 同一迁移内执行 `ALTER TABLE messages ADD COLUMN type VARCHAR NULL`（无默认值，无 CHECK 约束），保留 `NULL` 表达"普通对话消息"。验证：`alembic upgrade` 后 `\d messages` 列含 `type`，可空；回滚后列消失。
- [ ] 1.3 同一迁移不收紧 `trips.status` 列（保持 `VARCHAR`）与 `trips.conversation_id` 列（保持 `NULLABLE`），仅新增 `deleted_at`。验证：迁移脚本不含 `ALTER COLUMN ... TYPE` 或 `NOT NULL` 等破坏性 DDL。

## 2. 领域层（实体与枚举）

- [ ] 2.1 改写 `backend/src/domain/entities/trip.py:17-23` 的 `TripStatus` 枚举：仅保留 `PLANNING = "planning"` 与 `GENERATED = "generated"`；删除 `GENERATING`/`DRAFT`/`CONFIRMED`/`ARCHIVED`/`DELETED`/`FAILED` 全部旧值（不留别名与 deprecated 注释）。同步更新 `Trip.status` 默认值为 `TripStatus.PLANNING`。验证：`grep -rn 'TripStatus\.\(GENERATING\|DRAFT\|CONFIRMED\|ARCHIVED\|DELETED\|FAILED\)' backend/` 仅命中本任务文件本身的旧定义位置（迁移前清零后应为空）。
- [ ] 2.2 在 `Trip` dataclass 上新增 `deleted_at: datetime | None = None` 字段（位置在 `conversation_id` 之后）。验证：`from src.domain.entities.trip import Trip; Trip(user_id=..., destination=..., date_range=...)` 不报缺参错误；`trip.deleted_at is None` 默认值生效。
- [ ] 2.3 新建 `backend/src/domain/value_objects/message_type.py` 定义 `MessageType` 字符串枚举，首个值 `GENERATION_FAILED = "generation_failed"`；并在 `backend/src/domain/entities/conversation.py` 的 `Message` dataclass 上新增 `type: MessageType | None = None` 字段（位置在 `content` 之后）。验证：`from src.domain.value_objects.message_type import MessageType; Message(role="assistant", content="...")` 不报缺参错误；`message.type is None` 默认值生效。

## 3. ORM 模型与仓储

- [ ] 3.1 改写 `backend/src/infrastructure/persistence/models.py:31` 的 `TripModel.status` 默认值为 `"planning"`；同文件新增 `deleted_at: datetime | None = Field(default=None)` 列（无 `index=True`，列表过滤走 `WHERE deleted_at IS NULL` 扫描成本可接受）。验证：`python -c "from src.infrastructure.persistence.models import TripModel; TripModel(user_id=..., city='x', country='y', start_date=..., end_date=...)"` 实例化成功，`status == 'planning'` 且 `deleted_at is None`。
- [ ] 3.2 同文件 `MessageModel`（约第 79-83 行）新增 `type: str | None = Field(default=None, max_length=32)` 列。验证：实例化 `MessageModel(conversation_id=..., role='assistant', content='...')` 成功，`type is None`。
- [ ] 3.3 改写 `backend/src/infrastructure/persistence/trip_repository.py`：`list_by_user` 改为 `SELECT ... WHERE user_id = :uid AND deleted_at IS NULL`；`get_by_id` 对 `deleted_at IS NOT NULL` 的行程返回 `None`（与不存在同语义）；`delete` 由 `session.delete(model)` 改为 `UPDATE trips SET deleted_at = NOW() WHERE id = :id AND user_id = :uid AND deleted_at IS NULL`。验证：`tests/infrastructure/persistence/test_trip_repository.py` 的对应三个用例通过（fixture 含一条软删行 + 一条未软删行，验证 list/get/delete 行为）。
- [ ] 3.4 改写 `backend/src/infrastructure/persistence/conversation_repository.py` 的 `append_message` 实现，让 `message.type` 字段写入 `messages.type` 列（None 写入 NULL）。验证：`tests/infrastructure/persistence/test_conversation_repository.py` 中 fixture 追加一条 `type=MessageType.GENERATION_FAILED` 消息，`SELECT type FROM messages WHERE id = ...` 返回 `'generation_failed'`。

## 4. 应用层用例

- [ ] 4.1 改写 `backend/src/application/use_cases/trip_use_cases.py:30-52` 的 `create_trip`：`conversation_id` 参数改为 `UUID`（去掉 `| None`），未携带时直接 `raise ConversationNotFoundError("conversation_id is required")`；归属校验改为 `if self.conversations is None: raise RuntimeError(...)`（必传依赖）；同步更新 route schema（5.1）。验证：`tests/application/use_cases/test_trip_use_cases.py::test_create_trip_without_conversation_raises` 通过。
- [ ] 4.2 改写 `complete_generation`（同文件 54-67 行）：成功分支 `trip.status = TripStatus.DRAFT` → `TripStatus.GENERATED`；失败分支删除"置 `FAILED`"逻辑，改为在同一 DB 会话内写一条 `Message(role='assistant', content=..., type=MessageType.GENERATION_FAILED)` 到 `trip.conversation_id` 所属会话（需注入 `ConversationRepository` 到 `TripUseCases.__init__`，见 4.3）。验证：`test_complete_generation_failure_writes_message` 通过——mock planner 抛异常，断言：① trip.status 仍为 PLANNING；② 同一会话末条消息 `type == 'generation_failed'`；③ 行程未被发布 `status=FAILED` 事件。
- [ ] 4.3 `TripUseCases.__init__` 的 `conversations` 参数从可空改为必传（移除 `| None`）；`TripUseCases` 内部加私有方法 `_write_failure_message(trip, error)` 集中失败消息构造（含错误信息拼装）。验证：`TripUseCases(...)` 实例化在缺 conversations 时 raise TypeError；`_write_failure_message` 单测覆盖字符串模板稳定。

## 5. 异步任务（worker 接线）

- [ ] 5.1 改写 `backend/src/infrastructure/jobs/tasks.py:11-19` 的 `generate_itinerary`：构造 `TripUseCases` 时传入 `conversations=SQLModelConversationRepository(session)`（缺失此接线 worker 写消息时 NPE）。验证：`worker` 进程启动后队列里有任务时执行不报错；`tests/infrastructure/jobs/test_tasks.py` 中构造含 mock conversations 的 e2e 测试通过（mock planner 抛异常 → 断言数据库出现 `type='generation_failed'` 消息行）。
- [ ] 5.2 验证失败消息与行程状态保存在同一 SQLAlchemy session/事务内——成功时事务提交、失败时事务回滚（含状态未变更、消息未写入）。验证：mock planner 抛异常时，若消息写入 raise 则 trip.status 必须仍是 PLANNING（不能翻 GENERATED）；可用 SQLAlchemy `after_begin`/`after_rollback` 钩子写一个针对性单测。

## 6. API 与路由层

- [ ] 6.1 改写 `backend/src/presentation/schemas/trips.py` 的 `CreateTripRequest`：将 `conversation_id: UUID | None = None` 改为 `conversation_id: UUID`（无默认值，Pydantic 自动报错未提供字段）。验证：`tests/presentation/test_trips_route.py::test_create_trip_missing_conversation_returns_422` 通过。
- [ ] 6.2 `TripOut.status` 字段保持字符串类型不变（前端 OpenAPI schema 兼容），但新增 `deleted_at: datetime | None` 字段（API 层不暴露给消费者用，但 ORM 转换层需映射）。验证：`TripOut.model_validate(trip).deleted_at` 在软删行上为时间戳、未软删行为 None。

## 7. 全文清理与归档前验证

- [ ] 7.1 全仓 grep `TripStatus\.(GENERATING|DRAFT|CONFIRMED|ARCHIVED|DELETED|FAILED)` 与 `status\s*=\s*['"]failed['"]` 等旧值字面量，全部清零（除迁移脚本内的 `WHERE status IN (...)` 字面映射语句）。验证：`grep -rn` 命中数 = 0；CI lint 任务通过。
- [ ] 7.2 全仓 grep `session\.delete\(.*[Tt]rip` 与 `repository\.delete\(`（实际硬删的入口）应仅出现在迁移脚本或测试 fixture。验证：`backend/src/` 下不再有 `session.delete(trip_*)` 调用；删除操作统一走 `trip_repository.soft_delete`（3.3 改名 `delete`）。
- [ ] 7.3 运行 `cd backend && basedpyright src/` 类型检查，错误数为 0。验证：`basedpyright` 输出 `0 errors, 0 warnings`。
- [ ] 7.4 运行 `cd backend && pytest` 全量测试，失败数为 0；新增/修改用例全部通过。验证：`pytest --tb=short` 退出码 0；新写的 `test_create_trip_requires_conversation`、`test_complete_generation_writes_failure_message`、`test_list_excludes_soft_deleted`、`test_get_soft_deleted_returns_none`、`test_delete_is_soft` 五个用例全绿。
- [ ] 7.5 在 OpenSpec 流程上 review 一遍本 change 的 `proposal.md` / `specs/**` / `design.md` / `tasks.md` 与代码实现是否一致——特别核对：①「行程必归属会话」的 spec 与 `create_trip` 缺 conversation_id 时 raise 的代码逻辑匹配；②「生成失败写消息」的 spec 与 `complete_generation` 失败分支的代码逻辑匹配；③「读路径过滤软删」的 spec 与 `list_by_user` / `get_by_id` 的 SQL 匹配。验证：review 记录写入 `mine/` 下变更说明文件（不在本任务内）。

## 8. 归档与收尾

- [ ] 8.1 运行 `openspec validate trip-status-2state` 仍通过（代码改动不应回退 spec）；运行 `openspec archive trip-status-2state --yes` 将本 change 归档进 `openspec/specs/` 基线。验证：`openspec/changes/` 不再含 `trip-status-2state` 目录；`openspec/specs/trip-generation/spec.md` 与 `conversation-session/spec.md` 已是基线（与原文件内容一致即说明归档正确合并）。
- [ ] 8.2 按项目惯例执行收尾四步（需用户显式同意 git 写操作）：① 分类提交（docs → chore → feat → test，测试末批）② `openspec validate` 复跑 ③ `openspec archive` ④ `git merge --no-ff feat/trip-status-2state` 合回 main，merge 后重跑 `basedpyright` + `pytest`。验证：`git log --oneline | head -10` 含本 change 全部提交；`main` 分支 `basedpyright` 与 `pytest` 全绿。