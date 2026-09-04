## Why

当前行程状态枚举有 6 个值：`generating / draft / confirmed / archived / deleted / failed`。其中 `archived`、`confirmed`、`draft` 表达的是「业务阶段 / 锁定态」，但产品决策是**行程始终可编辑、无锁定态**；`deleted` 是未被任何用例或仓储引用的废弃状态值（实际删除走 `trip_repository.delete` 的硬删除），残留会误导领域模型语义；`failed` 作为终态迫使失败行程必须翻状态，无法在对话流里直接重试。这既让「我的行程」列表分组、详情页状态徽标、方案页标签都变得复杂（见同日画板调整），也与「对话为唯一骨架、结构化行程为真相源」的方向冲突。

将状态收敛为 2 值（`PLANNING` 规划中 / `GENERATED` 已生成），并把失败与删除从「状态」中剥离，可让前端列表分组、详情徽标、失败重试都回到简单模型，且与 2026-09-04 拍板的行程状态枚举 6→2 方向一致。

## What Changes

- 行程状态枚举由 6 值收敛为 2 值：`PLANNING`（方案未就绪，涵盖生成中与生成失败等待重试）与 `GENERATED`（方案已生成，可查看、编辑、重新规划）。生成成功后行程置 `GENERATED`（替代原 `draft` 终态）。
- 生成失败的语义移出状态枚举：生成任务失败时不再将行程置为 `failed` 终态，而是在所属会话写入一条类型为「生成失败」的消息，行程保持 `PLANNING`；消费侧（据会话末条消息类型展示失败气泡与行内重试）由前端变更承接。
- 删除改为标准软删除：清理未被任何代码引用的 `deleted` 状态值（死代码），改为在行程上新增 `deleted_at` 字段（可空，nullable）；删除操作由当前的硬删除（`session.delete`）改为置 `deleted_at`，保留数据行。读路径需同步过滤——列表查询（`list_by_user`）仅返回 `deleted_at IS NULL` 的行程，详情查询（`get_by_id`）对已软删行程返回 404，避免已删行程重现于「我的行程」。
- 行程须绑定会话（已决议）：行程不能脱离会话独立存在，创建请求必须携带 `conversation_id`，移除原 `UUID | None = None` 的会话可选向后兼容路径；会话归属校验失败则拒绝创建。生成失败时行程必有归属会话，可直接写入 `GENERATION_FAILED` 消息，原「无会话失败分支」不再存在。存量 `conversation_id` 为空的行程属历史数据，本变更不强制回填，仅约束新建路径。
- 数据迁移：既有行程按明确映射转换——`generating / draft → PLANNING`、`confirmed / archived → GENERATED`、`failed → PLANNING`（存量失败行程不回补消息，仅保留 `PLANNING` 等待迁移后重试）；无 `deleted` 状态行无需处理，仅新增 `deleted_at` 可空列、不回填历史数据；迁移需保证既有唯一约束不受影响。
- 状态流终态语义：原 spec 中 `draft / failed` 为终态关闭状态流；新模型下仅 `GENERATED` 关闭状态流，`PLANNING` 非终态、失败消息由独立的消息流推送。终态判定如何与消息流衔接在 design.md 决议，本 proposal 仅标注为待定项。

## Capabilities

### New Capabilities

（无新增能力；本变更是对既有行程领域模型与生成链路的收敛。）

### Modified Capabilities

- `trip-generation`：行程状态契约由 `generating/draft/failed` 等终态语义改为 `PLANNING/GENERATED` 两态；生成失败不再翻行程状态，改为写入会话「生成失败」消息；实时状态流与详情页实时呈现的终态判定随之调整；行程读取过滤软删除（`list_by_user` 仅返 `deleted_at` 为空、`get_by_id` 对软删返 404）并入本能力。
- `conversation-session`：新增会话消息 `type` 字段（承载 `GENERATION_FAILED` 等语义类型），由本变更 ADDED「会话消息类型字段」需求定义；该字段为 `trip-generation`「生成失败写入会话消息」需求所引用，使生成失败消息可被消费侧据 `type` 区分。

## 明确不做（边界）

- 本变更仅改后端领域模型、持久化与生成链路；前端列表分组、详情页「继续对话 / 重新规划」入口、方案页标签、失败气泡渲染等状态展示对齐不在本变更内，由后续前端变更承接。
- 行程的硬删除、批量删除、恢复（undelete）不在本变更内。
- 重新规划（以结构化行程为 seed 新开会话 + 新行程）的具体实现不在本变更内，但其依赖的 2 态状态模型由本变更提供。

## Impact

- 领域层：行程状态枚举收敛为 2 值（`PLANNING`/`GENERATED`）；新增 `deleted_at` 软删字段；会话消息新增 `type` 字段（承载 `GENERATION_FAILED`，由本变更在 `conversation-session` 能力中定义）以承载生成失败。
- 应用层：生成用例不再置 `failed` 终态，改为写「生成失败」消息；删除由硬删除改为置 `deleted_at`；`list_by_user` / `get_by_id` 需过滤软删（关键契约变化，否则已删行程重现于列表/详情）。
- 基础设施层：新增迁移（2 态映射 + `deleted_at` 可空列）；调整 ORM 模型与仓储读写。
- 规范层：修改 `trip-generation` 能力文档以反映 2 态模型、失败即消息、软删语义。
