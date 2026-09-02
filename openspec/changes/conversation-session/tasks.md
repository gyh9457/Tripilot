# Tasks

## 1. 基础设施：持久化模型与迁移（D1 / D2）

- [x] 1.1 新增 SQLModel 持久化模型 `ConversationModel`（`backend/src/infrastructure/persistence/models.py` 或独立文件）：`id`(UUID,PK)、`user_id`(FK→users.id)、`created_at`、`updated_at`；**会话侧不建 trip 反向字段**（D1 单侧 FK）
- [x] 1.2 新增 `MessageModel`：`id`(UUID,PK)、`conversation_id`(FK→conversations.id, cascade)、`role`(枚举 user/assistant)、`content`(Text)、`created_at`
- [x] 1.3 在 `TripModel`（`backend/src/infrastructure/persistence/models.py`）新增可空列 `conversation_id`(FK→conversations.id)
- [x] 1.4 新建 Alembic 迁移：建 `conversations`/`messages` 两表、给 `trips` 加 `conversation_id` 列；**`upgrade()` 开头按外键顺序 `DELETE FROM trip_items; DELETE FROM days; DELETE FROM trips;` 清空测试数据**（D2）。⚠️ 硬性提醒：部署到任何可能含真实数据的环境前，先移除该 DELETE 段
- [x] 1.5 验证：迁移可 `alembic upgrade head` 成功，表结构与 FK 符合预期

对应 spec: conversation-session（创建会话 / 列出 / 详情 / 追加消息）、trip-generation（行程创建立即返回 / 行程详情包含所属会话标识）；design D1 / D2

## 2. 领域层：实体与接口（D1）

- [x] 2.1 新增领域实体 `Conversation`（`backend/src/domain/entities/conversation.py`）：`id`、`user_id`、`created_at`、可选 `trip_id` 引用（仅持有 id，不反向持有 Trip 对象）
- [x] 2.2 新增领域实体 `Message`：`id`、`conversation_id`、`role`、`content`、`created_at`
- [x] 2.3 在 `Trip` 实体（`backend/src/domain/entities/trip.py`）新增 `conversation_id: UUID | None`
- [x] 2.4 新增 `ConversationRepository` 接口（`backend/src/domain/interfaces/conversation_repository.py`）：`create` / `list_by_user` / `get_with_messages` / `append_message`；`get` 语义内含归属校验（非所有者视为不存在）
- [x] 2.5 验证：`basedpyright` 实体与接口贯通无报错

对应 spec: conversation-session（4 个 requirement）；design D1

## 3. 基础设施层：仓储实现（D1 / D3）

- [x] 3.1 实现 `ConversationRepository`（SQLModel 版，`backend/src/infrastructure/persistence/conversation_repository.py`）：建会话、按 user 列表（按 `updated_at` desc）、带消息详情（按 `created_at` 升序）、追加消息；会话归属校验失败抛 `NotFoundError`（映射 404，不泄露存在性）
- [x] 3.2 在 `TripRepository` 支持 `conversation_id` 写入与按会话查询；创建行程携带 `conversation_id` 时校验会话归属同一用户（D3：校验而非自动补建会话）
- [x] 3.3 验证：仓储单测覆盖列表 / 详情 / 追加 / 越权返回空（→404）

对应 spec: conversation-session（列出 / 详情 / 追加 / 越权被拒）、trip-generation（携带会话创建 / 会话归属校验）；design D1 / D3

## 4. 应用层：用例（D3）

- [x] 4.1 新增 `CreateConversationUseCase`（`backend/src/application/use_cases/conversation_use_cases.py`）：接收 user + 可选 `trip_id`，建会话；若带 `trip_id` 校验该 trip 归属同一用户后写入 `trip.conversation_id`（D3 创建顺序收敛：会话先建、行程后挂）
- [x] 4.2 新增 `ListConversationsUseCase`：返回当前用户会话摘要（不含消息；按 design D1 单向外键，会话侧不携带 trip_id）
- [x] 4.3 新增 `GetConversationUseCase`：返回会话元数据 + 按时间升序消息；越权返回 None → 404
- [x] 4.4 新增 `AppendMessageUseCase`：向自有会话追加 `role`+`content` 并持久化，**不触发任何 LLM 流程**（纯记录）；越权返回 None → 404
- [x] 4.5 修改 `CreateTripUseCase`（`backend/src/application/use_cases/trip_use_cases.py`）：创建请求可选 `conversation_id`；携带时校验会话归属同一用户后设 `trip.conversation_id`；不携带则留空（D3 向后兼容「不携带亦合法」）
- [x] 4.6 修改行程详情用例/响应：包含 `conversation_id`（若存在）
- [x] 4.7 验证：`basedpyright` 用例层贯通

对应 spec: conversation-session（4 个 requirement）、trip-generation（行程创建立即返回 / 行程详情包含所属会话标识）；design D3

## 5. 表现层：路由与 schema（D3）

- [x] 5.1 新增 `backend/src/presentation/routes/conversations.py`：`POST /conversations`（创建，可选 trip_id）、`GET /conversations`（列表）、`GET /conversations/{id}`（详情含消息）、`POST /conversations/{id}/messages`（追加消息，纯记录、不调 parse）
- [x] 5.2 在 `app.py` 以 `prefix="/api/v1"` 挂载（与现有 routes 一致）
- [x] 5.3 新增 schemas（`backend/src/presentation/schemas/conversations.py`）：`ConversationCreate`(可选 trip_id)、`ConversationSummary`(不含 trip_id，design D1 单向外键)、`ConversationDetail`(含 messages)、`MessageCreate`(role+content)、`MessageOut`
- [x] 5.4 在 `TripCreate`（`backend/src/presentation/schemas/trips.py`）新增可选 `conversation_id`；`TripOut` 新增 `conversation_id`
- [x] 5.5 所有端点经 `get_current_user` 注入并做归属校验，越权返回 404（与 trip-generation 口径一致）
- [x] 5.6 验证：路由单测——四端点正常路径 + 越权 404 + 追加消息不触发 LLM（mock extractor 断言未调用）

对应 spec: conversation-session（4 个 requirement，含越权被拒 404）、trip-generation（携带会话 / 不携带 / 归属校验 / 详情含会话标识）；design D3

## 6. 测试

- [x] 6.1 后端单测：创建空会话 / 创建并关联行程（conversation_id 指向正确）/ 列表排序 / 详情含消息升序 / 追加 user&assistant 消息纯记录
- [x] 6.2 后端单测：越权读取详情 404、越权追加 404（不泄露存在性）
- [x] 6.3 后端单测：创建行程携带会话（conversation_id 写入）、不携带留空、会话归属校验拒绝、行程详情返回 conversation_id
- [x] 6.4 验证：运行 `basedpyright` + `pytest` 全绿

## 7. 规范措辞验证

- [x] 7.1 核对 spec 与实现一致：append 端点确不调 `/trips/parse`、不触发行程生成；会话↔行程 1:1（FK 仅单侧）；存量测试数据已在迁移中清空；越权口径 404（纯验证，无代码改动）
