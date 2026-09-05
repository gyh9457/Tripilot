# Design: trip-status-2state

> 本文档聚焦「怎么做」的决策与取舍。Why 与 What 见 `proposal.md`，契约字段见 `specs/trip-generation/spec.md` 与 `specs/conversation-session/spec.md`。

## Context

### 现状约束（这些约束决定了本设计的取舍空间）

**领域层**
- `TripStatus` 枚举 6 值（`backend/src/domain/entities/trip.py:17-23`），但 grep 实测**仅 `GENERATING`/`DRAFT`/`FAILED` 三值被读写**，另三值（`CONFIRMED`/`ARCHIVED`/`DELETED`）是定义里挂了名但零调用的死代码。
- `Trip.conversation_id` 是 `UUID | None`，可空无约束（`trip.py:56`）；实际 DB 已加唯一索引 `uq_trips_conversation_id`（迁移 `b2c3d4e5f6a7`），但**索引允许多个 NULL**，与代码层的"None 也合法"兼容。
- `trip_use_cases.py:36` 的 `conversation_id: UUID | None = None` 仍是向后兼容写法；归属校验仅在 `conversation_id is not None` 时跑——**spec 已改必填，代码未跟**。
- `trip_use_cases.py:53,62` 写 `DRAFT`/`FAILED`；`planner.py:53,57` 也写 `DRAFT`/`FAILED`——两处需同步收敛到 `GENERATED` / `PLANNING`。

**基础设施层**
- `TripModel.status: str = "generating"`（`models.py:31`）是**自由字符串列**，无 CHECK 约束、无枚举类型；枚举收敛完全靠应用层。
- `MessageModel` 仅含 `role`/`content`（`models.py:79-83`），**无 `type` 列**——失败消息的语义类型需新增列。
- 迁移链当前 head = `b2c3d4e5f6a7`；新迁移需挂其后。
- 删除走 `session.delete(model)` 硬删（`trip_repository.delete`），`deleted_at` 列**完全不存在**——软删是新加列。

**消费侧**
- 3 个前端 change 消费本变更契约（`trip-detail-actions` / `trip-list-2state` / `plan-ui-2state`），本变更不直接改前端代码，但需保证契约足够支撑它们的实现。
- API 层 `TripOut.status` 当前类型注解需配合收紧（避免 OpenAPI schema 出现未声明的旧值）。

### 已落地的先决条件

- 历史行程数据已通过 `backend/scripts/delete_historical_trips.py --apply` 清空（2026-09-04），库内无脏数据。
- `trips.conversation_id` 唯一约束 `uq_trips_conversation_id` 已生效，可承载 1:1 约束。
- 迁移环境与 DSN 链路已知（`backend/.env` 的 `postgresql+asyncpg://` 前缀需在脚本中归一化为 `postgresql://`）。

## Goals / Non-Goals

**Goals**
- 把 `TripStatus` 收敛到 2 个活跃值（`PLANNING` / `GENERATED`），移除全部死代码。
- 把删除从硬删除替换为 `deleted_at` 软删，保留数据行。
- 把生成失败的语义从「状态翻 `FAILED`」迁移到「会话消息 `type=GENERATION_FAILED`」，行程保持 `PLANNING`。
- 把行程创建从「会话可选」收紧为「会话必填」（代码与 spec 对齐）。
- 在不留悬空引用的前提下完成所有改动，`openspec validate` + alembic upgrade head + 全量 pytest 三绿。

**Non-Goals**
- 前端列表/详情/方案页的状态展示对齐——由 `trip-detail-actions` / `trip-list-2state` / `plan-ui-2state` 三个 sibling change 承接。
- 数据库层的 enum 类型约束 / CHECK 约束——保持 `status: str` 自由字符串，应用层兜底（与既有写法一致）。
- 历史 `failed` 行程回填 `GENERATION_FAILED` 消息——历史失败已无源信息可追溯，且无用户受影响。
- 行程的批量删除、undelete 接口——超出本变更范围。
- 把 `TripModel.conversation_id` 列收紧为 `NOT NULL`——历史孤儿行程仍依赖 NULL 语义。

## Decisions

### 决策 1：状态值映射（6→2）

| 旧值 | 新值 | 备注 |
|---|---|---|
| `generating` | `PLANNING` | 创建即此值，行为不变 |
| `draft` | `GENERATED` | 原"已生成但未确认"语义与新"已生成"合并 |
| `confirmed` | `GENERATED` | 死代码，行为合并 |
| `archived` | `GENERATED` | 死代码，行为合并 |
| `deleted` | 物理删行 + 新增 `deleted_at` 替代 | 死代码删除路径 |
| `failed` | `PLANNING`（不回补消息） | 历史失败行无失败上下文可写 |

**替代方案考虑过**：
- 保留 `failed` 作为 `PLANNING` 的子状态（`status='planning'` + 内部 `last_failure_at` 字段）：**否决**——增加领域复杂度，但失败现由消息承载已足够表达，不需在行程实体重复存一份。

### 决策 2：软删以 `deleted_at` 时间戳 + 读路径过滤实现，不引入 `is_deleted: bool` 标记

- 单一可空时间戳既表达"删除时刻"（未来若做 undelete 可直接利用），又便于按 `deleted_at` 索引查询。
- 列表查询：`list_by_user` 加 `WHERE deleted_at IS NULL`。
- 详情查询：`get_by_id` 对 `deleted_at IS NOT NULL` 返回 404（如同不存在），**不返回软删标记**——对调用方语义干净。
- `TripModel.deleted_at: datetime | None = None`，无默认值函数（避免覆盖 `_utc_now` 的显式语义），`Field(default=None)` 即可。

**替代方案考虑过**：
- `is_deleted: bool` 标记：**否决**——需另一列存删除时刻，字段密度低。
- 删除走 `status='deleted'` 而非新加列：**否决**——与"状态只有 2 值"的目标直接冲突，且无法区分"未删除"与"待删除"。

### 决策 3：`TripStatus` 枚举彻底删旧值，不保留别名

- `TripStatus` 只保留 `PLANNING` / `GENERATED` 两常量；`CONFIRMED` / `ARCHIVED` / `DELETED` 直接删除，不留别名（`# legacy alias` 注释都不留）。
- 保留别名的代价：枚举仍是 6 值（grep 还会命中），且下游若误用旧名不会报错——**违反"砍到 2 值"的初衷**。
- 实施前 grep 全仓，删除所有旧枚举值引用（`trip_use_cases.py` / `planner.py` / 任何测试 fixture）。

**替代方案考虑过**：
- 保留旧值为 `_DEPRECATED_*` 内部别名 + 运行时 warn：**否决**——本变更目的就是消除歧义。

### 决策 4：失败消息由 arq worker 的 `complete_generation` 写入，而非 use case 异常分支

- 当前链路（`trip_use_cases.py:49-65`）：`save → enqueue → return`；`tasks.complete_generation` 在 worker 进程内调 `planner.generate` 并捕获异常。
- 失败消息写入会话应在 `complete_generation` 的 `except` 分支内，与「行程保持 `PLANNING`」在同一原子操作内——保证**两者同进同退**，避免出现"行程已 GENERATED 但消息已写失败"或反之。
- use case 的 `enqueue_trip_generation` 不需要感知失败处理逻辑，保持薄壳。

**替代方案考虑过**：
- use case 异常分支统一处理：**否决**——LLM 异常发生在 worker 进程（arq 队列消费时），use case 早已 return，无法捕获。
- 引入事件总线（`trip.generation.failed`）：**否决**——本项目无事件总线基建，得不偿失；直接写消息仓储即可。

### 决策 5：`MessageModel.type` 字段定义为可空字符串，无 DB 约束

- `type: str | None = None`（默认 None 表达"普通对话消息"）；`GENERATION_FAILED` 是首枚举值，由 spec 登记。
- 不加 CHECK 约束：未知类型由消费端（前端）兜底渲染"未知系统消息"——给未来类型（如 `REFINE_FAILED` / `REGENERATE_STARTED`）留扩展空间。
- 列类型保持 `String`（不加 `max_length`）——与 `role` 字段行为对齐。

**替代方案考虑过**：
- `type: str = "user"` 强制非空默认值：**否决**——历史消息无 type，回填成本高且无业务价值；让 None 表达"普通消息"最干净。
- Postgres enum 类型：**否决**——与决策 1 的"应用层兜底、不加 DB 约束"一致。

### 决策 6：`TripModel.conversation_id` 列保持可空，仅在应用层做"创建必填"

- DB 列维持 `nullable=True` + `unique=True`（即保留 `uq_trips_conversation_id`）。
- 应用层（`CreateTripUseCase.execute` / route schema）做必填校验：未携带 → 422。
- 历史孤儿行程（`conversation_id IS NULL`）保留不动；新建路径不允许 NULL。

**替代方案考虑过**：
- DB 层 `NOT NULL`：**否决**——迁移期已有数据 `conversation_id` 全部非空（清理脚本已跑过），但**保险起见不收紧**；万一有遗漏孤儿，加 `NOT NULL` 会失败，且应用层校验已足够防新建路径污染。

### 决策 7：`TripModel.status` 列类型保持 `String`，不引入 enum 或 CHECK

- 与既有写法 `status: str = "generating"` 一致；应用层用 `TripStatus` Python 枚举在边界处收敛。
- 加 CHECK 约束（如 `CHECK (status IN ('planning','generated'))`）可在迁移中加，**但当前不加**——理由：
  1. 加约束会触发历史脏值（理论上已清空，但仍需 SELECT DISTINCT 防御）
  2. 与决策 1"彻底砍枚举"的取舍呼应——应用层 + 测试覆盖足够兜住
  3. 若未来真出现脏值，CHECK 反而会阻断业务，比"应用层抛错"更难恢复

**替代方案考虑过**：
- 加 CHECK 约束：**否决**（见上）。
- 把列改为 Postgres enum 类型：**否决**——迁移复杂、回滚困难、且 Python 端 `TripStatus` 才是真理源。

### 决策 8：spec 操作采用「`REMOVED` + 重 `ADDED`」而非 MODIFIED 整块替换

- 「行程创建立即返回」需求混装了"返回时机"和"归属校验"两个正交关注点，且 scenario 名「创建成功返回 generating」/「不携带会话亦合法」已名实相悖。
- OpenSpec 的 MODIFIED 操作不允许改名也不允许删 scenario；唯一干净解法 = `REMOVED`（含 Reason+Migration）+ 拆成两条 `ADDED`（scenario 名全新命名）。
- 代价：丢 MODIFIED 追溯。考虑到本变更本就是对 `trip-generation` 的大幅重写，追溯价值有限。
- 已实施（2026-09-04 22:30），验证通过。

## Risks / Trade-offs

### 风险 1：历史 `failed` 行映射 `PLANNING` 后无对应失败消息 → UI 误显示"生成中"

- **Risk**：迁移后所有历史失败行程都是 `status=PLANNING` 但所属会话没有 `GENERATION_FAILED` 消息，UI 列表分组可能落入「规划中」分组且永远不跳。
- **Mitigation**：
  - 当前实际状态——历史行程已被 `delete_historical_trips.py --apply` 清空（2026-09-04 15:01），库内无 `failed` 行。
  - 前端 `trip-list-2state` change 负责 UI 呈现，可按 `created_at < migration_date` 加"历史数据"标识。
  - 若未来再出现此类孤儿行，决策 4 保证了从今往后失败一定有消息。

### 风险 2：软删行程与 `uq_trips_conversation_id` 唯一约束的交互 → 同一会话软删后无法新建行程

- **Risk**：用户对行程 A 软删后，若希望对同一会话再生成新行程，软删行 `conversation_id` 仍占着唯一索引（即便 `deleted_at IS NOT NULL`），新建会因唯一约束失败。
- **Mitigation**：
  - Postgres 唯一索引对 NULL 列允许多行——但**非 NULL 列只能一行**。
  - 用户软删后再生成的概率低，且本变更不提供 undelete（Non-Goals 已声明）。
  - 真实场景：软删通常意味着"放弃此行程"，用户一般开新会话 + 新行程，不在同一会话重试。
  - 若未来需支持"软删后重试同一会话"，可加"软删时同时置 NULL `conversation_id`"或"undelete 接口"——属后续 change。

### 风险 3：`MessageModel.type` 无 DB 约束 → 应用层漏改类型拼写会静默写入

- **Risk**：上游写入 `"GEN_FAILED"`（拼写错）或下游读取未登记的类型，会被静默接受，无 DB 层兜底。
- **Mitigation**：
  - 写侧：`complete_generation` 的失败分支用常量 `MessageType.GENERATION_FAILED`（Python 枚举），写拼写错会被 lint/type check 拦截。
  - 读侧：前端消费时按 `conversation-session` spec 登记的已知类型白名单渲染，未知类型渲染为"系统消息（未知类型）"，不崩溃。
  - 测试：枚举新增值时强制更新前端白名单 fixture。

### 风险 4：前端 sibling change 进度不一致 → 契约已变但前端未跟

- **Risk**：本变更后端落地后，前端 `trip-list-2state` 等可能未同期合并，列表分组仍按旧 6 值过滤会显示空。
- **Mitigation**：
  - OpenSpec 流程上 3 个 sibling change 都依赖本 change 的 spec 落地，archive 时机由各自决定。
  - 部署顺序文档化（本设计 Non-Goals 不写迁移步骤，但需口头同步运维/前端负责人）：后端合并 + 迁移跑在前端合并之前。
  - 前端 fallback：`Trip.status` 未知值渲染为「未知状态」而非崩溃。

### 风险 5：spec `REMOVED` 操作的 MODIFIED 追溯丢失

- **Risk**：「行程创建立即返回」走 `REMOVED` + 重 `ADDED` 后，archive 历史看不出它是从旧需求改来的，仅显示先删后加。
- **Mitigation**：
  - 已写入 `Migration` 字段："调用方契约不变，仅校验规则收紧"——足够后续追溯。
  - 接受代价：本变更本就是 `trip-generation` 大幅重写，MODIFIED 追溯价值有限。

### 风险 6：`complete_generation` 写消息失败时与"行程保持 `PLANNING`"的原子性

- **Risk**：若 `complete_generation` 在"更新行程为 GENERATED"成功后、写 `GENERATION_FAILED` 消息前崩溃，状态不一致。
- **Mitigation**：
  - 把两个写操作放在同一数据库事务：`update trip status → write message`；事务失败整体回滚，行程保持 `PLANNING`、消息不存在。
  - 失败消息写入失败属罕见（消息仓储与行程仓储同 DB、同 session），且即"未写"也不会出错——前端不显示失败气泡即可（与无失败消息=未失败 等同）。
  - 不引入 outbox/补偿机制——本项目无此基建，得不偿失。

### 风险 7：列类型维持 `String` 但应用层枚举收紧 → 边界处字符串误用

- **Risk**：ORM 层返回 `status` 是 `str`，使用方拿到字符串后可能误判（如 `status == 'failed'` 永远 false）。
- **Mitigation**：
  - 所有边界（route schema 序列化、use case 读写）用 `TripStatus` Python 枚举；ORM 读出后立即转枚举（`TripStatus(trip_model.status)`）。
  - 写侧 ORM `status` 字段统一接受 `TripStatus.value`（字符串值）。
  - 测试覆盖：枚举外的字符串写入应被 use case 拒绝（边界防御）。