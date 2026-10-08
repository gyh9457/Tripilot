# semantic-progress-stream — Design

## Context

见 [proposal.md](proposal.md)。现有 `/trips/{trip_id}/stream` 先校验当前用户的 Trip 所有权，再订阅 Redis 状态频道，推送 `status=PLANNING/GENERATED` 与 `failed`。前端 `GenerationProgressCard` 每 3 秒推进阶段。实际生成由 ARQ Worker、`TripUseCases.complete_generation`、LangGraph 的 generate/validate 节点、MCP 工具循环、封面图解析和数据库保存组成；校验失败会从 validate 回到 generate。Trip 只有 `PLANNING` / `GENERATED` 两态，生成失败消息写入所属会话。

## Goals / Non-Goals

**Goals:** 真实执行阶段、重连后最近阶段、同一 Trip 重跑隔离、终态收尾、完整方案持久化后展示、沿用现有状态及 trace 链路。

**Non-Goals:** 逐 Token 输出、部分行程展示、LangGraph checkpoint、为临时进度增加数据库列或迁移。

## Decisions

### 1. 分离业务状态与进度事件

现有 `event: status` 及其 `status`、`failed` 字段继续服务旧消费者。新增 `event: progress`，公开载荷固定为：

```json
{"trip_id":"uuid","run_id":"uuidv7","stage":"validating","seq":5,"occurred_at":"2026-09-28T06:00:00Z"}
```

`stage` 枚举见本 change 的 `trip-generation` delta spec。`run_id` 在入队前生成，作为 ARQ 参数传给 Worker；UUIDv7 的时间顺序让前端可比较新旧运行。`seq` 只在同一运行内递增，允许 `validating → generating` 这样的真实重试；不按阶段枚举的排列判断进度。`occurred_at` 是阶段开始时间，供刷新后计算该阶段已等待时长。失败细节仍从会话消息获取；进度事件只给出 `failed` 终态。状态事件可附可选 `run_id`，SSE 用它拦截旧运行状态；不改变原有 `status` / `failed` 语义。

备选方案是扩展 Trip 表或将阶段塞进 `status`。前者为临时数据引入迁移，后者破坏现有两态契约，因此采用独立事件。

### 2. 阶段只在真实边界发布

| 阶段 | 发布边界 |
|---|---|
| `queued` | 队列确认接收任务后；若 Worker 已先开始，则跳过迟到的 `queued` |
| `started` | Worker 通过 Trip/会话校验并开始本轮处理 |
| `generating` | 每次进入 LangGraph generate 节点；地图工具返回、失败或降级后恢复生成时再次发布 |
| `gathering_information` | 紧挨实际 MCP `call_tool` 之前，包括生成工具循环及封面图补取；只有打开会话或列出工具而未调用时不发布 |
| `validating` | 模型输出进入结构化及业务校验边界；不通过时下一次 generate 会再发布 `generating` |
| `enriching` | 校验通过后开始封面图解析；补取地图图片时短暂进入 `gathering_information`，结束后回到 `enriching` |
| `saving` | 完整计划已转换为 Trip，开始数据库持久化 |
| `completed` | 全部 Trip 数据提交成功后 |
| `failed` | 生成、校验、保存、队列提交、取消或超时失败并完成既有失败回流后 |

应用层持有单次运行的进度发送器；planner/图节点/封面图解析以显式回调报告上述真实边界，避免全局隐式状态。进度发布故障不改变 Trip 生成结果，但写入失败会进入安全的遥测错误记录。完成或失败阶段不携带方案 JSON、异常文本或工具内容。

### 3. Redis 快照与竞态

每 Trip 保存带有效期的当前运行标记与最近进度快照，沿用 Redis Pub/Sub 做实时事件。运行中每次真实阶段更新将两个键续期，默认保持 2 小时；完成或失败后将两个键的有效期缩为 1 小时，供近期重连恢复。两个值可通过环境变量调整，生产部署应按最长排队、重试窗口及用户重连需求设定。入队前原子地声明新 `run_id`、清除旧运行快照，并阻止旧运行继续发布；队列确认接收后才发布 `queued`。若 Worker 先于入队方发布 `started`，迟到的 `queued` 因序号较小而被丢弃。入队失败则将该运行收为 `failed`。阶段推进使用 Redis 条件事务，将“核对当前 `run_id` 与 `seq`、更新快照、发布消息”作为一个原子动作：旧运行、重复序号与终态后的迟到事件均被拒绝。新运行的 `run_id` 必须晚于当前运行，防止延迟声明写回旧标记。快照过期或 Redis 重启后，不推断具体阶段；既有 Trip 状态与会话失败消息仍是持久业务真值。

SSE 先订阅状态与进度频道，再读取 Trip 状态和最新快照。订阅与读取之间的发布留在 Pub/Sub 队列里；服务端按 `(run_id, seq)` 过滤快照和队列重复，消费实时消息前再次核对最新运行。状态消息若带旧 `run_id` 也过滤。前端使用同一规则防御网络重复、乱序及旧运行事件。UUIDv7 仅用于不同运行的先后，阶段先后仍以 `seq` 为准。

备选方案是只依赖 SSE `Last-Event-ID`；它无法恢复 Redis Pub/Sub 断线丢失的消息。持久事件流会增加存储和清理负担，本需求只需最近阶段，故采用短期快照。

### 4. 终态与 UI

成功时先保存完整 Trip，再发布现有 `GENERATED` 状态及 `completed` 进度；前端收到任一成功终态后停止订阅并 GET 完整 Trip。失败、取消和可捕获的超时沿用失败消息及 `failed` 状态帧，并发布进度 `failed`；SSE 关闭，前端退出等待态并读取会话失败信息。重连时 Trip 已是 `GENERATED` 则立即按现有状态流收尾；Trip 仍为 `PLANNING` 且快照为 `failed` 则按失败收尾。所有权校验发生在任何状态或快照发送前。

生成卡片只显示当前阶段、该阶段从服务端 `occurred_at` 起累计的等待时长及可离开说明；超过固定阈值仍处于同阶段时加「仍在处理中」。此计时器只更新等待秒数，不推进阶段。无有效快照时显示“等待服务端进度”，不臆测模型或地图阶段；不展示百分比和预计剩余时间。已有 `GET /trips/{id}` 仍是完整行程的唯一读取源。

### 5. 可观测性与安全

沿用 HTTP → ARQ → Worker 的 trace carrier 和现有状态发布/SSE 交付链路。阶段发布 span/event 只记录 `trip.id`、阶段枚举、耗时、成功/失败及稳定错误类型。Redis 的内部消息可带 trace carrier 以关联 SSE delivery span，但公开 `progress` 帧和快照严格按五字段白名单序列化。模型输出、用户文本、工具参数/结果、原始异常及凭据不得进入新增事件、日志或 span。

## Risks / Trade-offs

- **Redis 快照丢失或到期** → 只能回退到 Trip 状态和会话失败消息；无法恢复过期的中间阶段，前端显示“等待服务端进度”。
- **数据库与 Redis 无分布式事务** → 极短的崩溃窗口可能出现已保存 Trip 但进度终态未发布；重连时以数据库 `GENERATED` 为准。重跑与旧 Worker 的数据库写入竞态需要在最终保存前复核运行标识；不把临时进度当作业务真值。
- **Worker 被进程级强杀** → 无法执行取消处理和失败消息回流；进度快照会过期，需依赖现有任务运营恢复。普通异常、可捕获取消和超时应自动收尾并纳入测试。
- **地图补图发生在校验后** → 增加 `enriching` 阶段，使此段等待不被误称为正在校验或保存。

## Migration Plan

先扩展后端状态流和 Worker 发布，再切换前端展示。旧客户端忽略新的命名 `progress` 事件，继续消费 `status`。回滚前端后仍可运行旧状态流；回滚后端后前端应显示“等待服务端进度”，并继续用现有状态/失败消息收尾。无需数据库迁移。
