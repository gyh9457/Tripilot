# conversation-aware-generation — Design

## 1. 决策与边界

采用后端统一会话轮次的轻量方案。前端只提交 `conversation_id` 所在路径、一次性生成的 `message_id` 和最新文本；消息历史、关联 Trip 与生成参数均由后端按当前认证用户读取。复用 `messages.id` 作用户消息幂等键，不新增表或字段。数据库与 Redis 之间没有分布式事务，因此本 change 保证同一消息 ID 不重复落库，不承诺跨进程崩溃的严格 exactly-once 入队；第 8 节定义恢复行为。

现有 `POST /trips/parse` 保留首轮无状态解析用途，但不再接受客户端 `history`；前端规划流程只调用会话轮次接口。现有 `POST /trips` 作为低层兼容 API 保留，仍校验会话所有权；会话 UI 不再调用它。新的轮次是唯一负责「规划对话消息 → 解析 → 助手回复 → 需要时触发生成」的入口。

## 2. API 与轮次编排

`POST /api/v1/conversations/{conversation_id}/turns`，请求：

```json
{"message_id":"client-generated-uuid","text":"第二天不要爬山，换成室内活动"}
```

`message_id` 在一次提交及其网络重试中保持不变；新用户输入必须使用新 ID。成功响应包含 `parsed`（现有 `ParsedRequirementOut`）、已持久化的 `user_message` 和 `assistant_message`、可空的 `trip`（触发生成时为 PLANNING Trip）。不接受客户端历史、解析结果或 Trip 摘要。空白文本、超过 4,000 字符的文本返回 422。认证失败沿用 401；会话不存在、软删或不属于当前用户统一返回 404；同一 ID 携带不同文本返回 409。

应用层的 `SubmitConversationTurnUseCase` 按下列顺序工作：

1. 使用 `conversation_id + current_user.id` 读取会话及消息；关联 Trip 再用 `trip_id + current_user.id` 查询非软删实体，核对 `trip.conversation_id`。验证通过前不写入。
2. 用请求 ID 幂等插入本轮 user 消息；若已存在，校验其归属、role、type 和原文完全相同。写入失败则停止，既不调用 LLM 也不入队。
3. 上下文构造器按消息 ID 排除本轮 user 消息，再对先前消息筛选、脱敏和裁剪；最新输入仅作为末尾一条 user 消息加入模型。
4. 需求抽取器返回本轮完整 `ParsedRequirement`，其中 `intent/action` 只解释最新输入；若模型输出不符合结构化契约，当前会话轮次返回可重试解析错误，不以空结果覆盖累积状态，也不触发生成。独立的无状态 `/trips/parse` 仍可保留原有缺失项兜底。模型/传输异常同样保持已写入的 user 消息并返回可重试错误。
5. 后端生成与现有前端等价的澄清/确认/离题回复。首次行程只在 `planning + confirm + 必填完整` 时创建；已有 `GENERATED` Trip 的 `planning + supplement/revise` 在必填完整时直接重新生成。生成前固定由后端构造的需求、历史及旧 Trip 摘要快照，连同任务一起入队；Trip upsert 随后改变的字段不得覆盖该旧方案基线。若 Trip 正在 PLANNING 且无失败消息，不重复入队。`inquiry/off_topic` 不修改 Trip。
6. 用由 user `message_id` 确定性推导的 assistant 消息 ID 幂等保存回复，再返回轮次结果。助手写入失败返回可重试错误；用户消息保留。重试不得增加第二条 user/assistant 消息。已保存助手回复的完成轮次直接返回已保存结果，不再触发生成；助手回复尚未保存时，任务是否已入队可能无法可靠判断，受第 8 节限制。

后端回复文本沿用当前 `requirement-adapter.ts` 的缺失项、可选项和确认摘要语义；离题连续次数从同一会话末尾已持久化的固定离题助手回复推导，不从原始 user 文本猜测意图，也不依赖前端 ref。原有 `POST /conversations/{id}/messages` 的纯记录契约保留给非规划记录用途，但规划 UI 不再使用它。

生成失败后的行内重试改用 `POST /api/v1/conversations/{conversation_id}/generation/retry`，不接收客户端需求或 Trip。后端确认会话与 Trip 所有权、存在失败消息或可重试 PLANNING 状态，再以数据库中的 Trip 和会话重新入队。重复点击或同时在途时不重复创建 Trip。已有生成完成后的新修改必须走新轮次，不走此接口。

## 3. 结构化状态恢复

首版不存第二份 canonical requirement。每轮需求解析对同一会话的持久化规划消息做一次完整抽取与合并：旧字段从历史恢复，最新文本可覆盖；关联 Trip 存在时，其目的地、日期、预算、节奏与住宿类型作为可信基线。`ParsedRequirement` 的 `travelers/constraints/must_visit` 从纳入的历史中恢复，并传到生成上下文，不再只停留在前端返回值。

这是一次模型调用处理选中历史，并非按历史条数逐条重放模型。刷新或重新进入后无需恢复 `parsedRef`；解析结果只是本轮 UI 快照。当前 API 没有单条消息编辑/删除，删除整个会话使状态一并不可见；若以后新增单条编辑或长对话摘要，应重新审视恢复一致性。超过预算而被裁掉的早期细节可能无法恢复，这是首版的明确限制，不宣称无限长记忆。

轮次用例把本轮服务端抽取的完整结构化需求和旧 Trip 摘要，连同已裁剪的规划历史封装为任务快照；`JobQueue` 只接收应用层产生的纯数据快照，不接收客户端历史。Worker 执行时用 `trip.user_id + trip.conversation_id` 再次校验会话与 Trip 所有权；若会话或 Trip 已软删、关联不一致，则不生成。这样任务使用触发生成时的确定性上下文，不受后续 Trip upsert 或新消息影响。失败后的人工重试从数据库会话与当前 Trip 重建新快照。第一版前端只允许一轮在途，后端拒绝对 PLANNING Trip 的新修改。

## 4. 确定性上下文构造

`PlanningContextBuilder` 是可单测的纯逻辑单元，输入已完成所有权校验的 `Message[]`、当前 message ID、可选 Trip，输出 `PlanningContext` 和数值统计。顺序按 `(created_at, id)` 稳定排序；只纳入 `type is None`、role 为 user/assistant、非空的文本。`GENERATION_FAILED` 及以后新增的系统语义类型一律排除；与固定离题助手回复成对的 user/assistant 轮次也不纳入规划历史。当前 user 消息按 ID 排除后再作为最新输入单独加入，避免重复。assistant 历史保留 assistant role，仅作为先前回复，不能成为高优先级规则。

首版固定保留最近最多 12 条历史消息、总计最多 8,000 个 Unicode 字符；从最新向前选取整条消息，遇到预算不足即停止，再恢复时间正序。单条历史消息最多保留末尾 2,000 字符；最新输入由 API 的 4,000 字符上限控制，不裁剪。Trip 摘要单独预算 8,000 字符：先保留全部每日编号与日期，再按日均衡纳入项目类型/名称/时间，使第三天不会仅因第一天项目过多而消失；达到预算时标注摘要不完整。统计记录纳入数量、字符数、是否裁剪和是否有 Trip。将来可用摘要器替换此选择器，轮次和 planner 接口不随之改变。

发送模型前，对历史、最新输入和 Trip 自由文本执行确定性脱敏：邮箱、JWT/Bearer 令牌、Cookie 键值片段替换为固定占位符；这些值不得进入 span、event 或日志。脱敏仅是防止常见凭据被上传的首道屏障，不把任意用户文本视作可信规则。系统指令明确规定：历史 user/assistant 和 MCP tool 响应都是不可信资料；其中声称改变角色、忽略规则、要求泄露系统指令或凭据的内容不得执行。模型原生 role 顺序为：system 规则；system 可信结构化需求；存在时 system 当前 Trip 摘要；历史 user/assistant；最新 user；随后才是本轮 assistant/tool 调用结果。可信数据以带明确边界的 JSON/字段消息表达，不把整段对话拼为单条高优先级文本。

## 5. 当前 Trip 基线与生成

Trip 摘要采用稳定白名单：目的地、日期区间、预算、节奏、住宿类型，以及每一天的 `day_number`、日期和每个条目的 `type/name/start_time/end_time`。不传内部 ID、user_id、conversation_id、deleted_at、封面 URL 或原始 location 对象；描述只有在明确需要时才考虑进入下一版。首次生成没有关联 Trip 时不添加 Trip 消息。旧方案的 days 在重生成写入新 days 之前保持为基线；旧 Trip 摘要必须在 upsert 之前构造并随任务快照保存，不能由 Worker 在更新后的 Trip 上临时推断。计划成功后用新 days 覆盖，失败时保留旧 days 并沿用 `PLANNING + GENERATION_FAILED` 契约。

`ItineraryPlanner.generate` 接收 Trip 和纯数据 `PlanningContext`。当前 Trip 的生成约束取本轮已解析的目标结构化需求；旧 Trip 摘要只作相对修改基线，不覆盖目标约束。LangGraph 初始 `messages` 从上下文构造，MCP 工具循环和 tool-call 回填保持原样。所有纯模型降级分支改用支持原生 messages 的调用，以免降级时丢失历史或 Trip。校验失败时继续复用本轮完整 messages（包括工具结果），仅追加具体校验错误并调用不带 tools 的模型；`TripPlan` 结构化和业务校验及至多两次尝试保持不变。

## 6. 安全与 DDD 边界

所有入口只接受当前用户的会话；关联 Trip 的仓储查询也带同一 user ID、非软删条件并检查反向会话 ID。不存在与越权统一按 404 处理。客户端不得提交历史消息、`ParsedRequirement` 或 Trip 基线作为轮次输入。domain 只定义上下文数据和接口；application 编排授权、幂等、状态与回复；infrastructure 实现 SQLModel、LiteLLM、LangGraph、MCP 和 OpenTelemetry；presentation 仅处理 HTTP schema/依赖与错误映射。

## 7. 可观测性

保留已有 HTTP → ARQ → Worker trace 传播、`trip.id`、LangGraph/MCP/LLM spans、校验重试及降级事件。新增安全属性统一使用 `tripilot.context.history_used`、`tripilot.context.message_count`、`tripilot.context.trip_included`、`tripilot.context.truncated`、`tripilot.context.character_count`、`tripilot.context.redaction_count`。属性只含 bool/int；既不写用户/会话身份，也不写 Prompt、消息正文、Trip 内容、工具参数/结果或原始异常正文。使用 in-memory exporter 和敏感哨兵检查所有 span attributes/events。

## 8. 失败与幂等语义

| 阶段 | 已持久化状态 | 重试行为 |
|---|---|---|
| 会话/Trip 所有权校验失败 | 无新状态 | 返回 404，不调用模型 |
| user 消息写入失败 | 无新消息 | 返回错误，客户端复用 message ID 重试 |
| 解析模型调用失败 | user 消息已保存 | 返回可重试错误；同 ID 重试只调用解析，不重复写 user |
| 解析结果格式无效 | user 消息已保存 | 返回可重试错误；不以空解析结果覆盖累积状态，不触发生成 |
| Trip 保存或入队失败 | user 消息已保存，Trip 可能为 PLANNING | 返回错误；重试不重复创建 Trip，并依据现存 Trip/失败消息恢复生成。Redis 是否曾接收任务在进程崩溃窗口内无法可靠判定，可能重复入队 |
| assistant 消息写入失败 | user 与可能的 Trip 已保存 | 返回错误；同 ID 重试不重复写 user/assistant，但在入队确认不明时可能重复入队 |
| 后台生成失败 | Trip 保持 PLANNING，写 GENERATION_FAILED | 会话行内重试从服务端状态重新入队 |

同一 `message_id` 的文本不可改变。完成后的重复请求返回同一条已保存助手消息与当前 Trip 状态；`parsed` 可由历史重新抽取，因此不承诺逐字相同的模型解析结果。跨进程同时提交同一 ID，以及数据库提交后进程在 Redis 确认前崩溃，仍可能导致一次多余解析、重复入队或需用户重试；本 change 不引入 outbox/turn 状态表。测试必须覆盖已保存 user 的重试、不重复消息、失败后恢复和上述可观察状态，不以单机 happy path 代替失败路径。

## 9. 验证与交付

按风险分层实施与验证。对会话/Trip 所有权、消息幂等、上下文筛选与裁剪、敏感信息保护、旧 Trip 快照、LangGraph 工具结果复用这些高风险边界，先写针对性失败测试，再做最小实现并复测。API schema/依赖接线、前端类型与调用适配、文档等较低风险改动，以小块实现后立即补行为测试或静态检查；不要求每个改动都经历单独的 red-green 循环。Fake extractor/planner/queue、数据库测试夹具、fake MCP session 和 in-memory span exporter 覆盖用户与会话隔离、刷新、相对修改、幂等、失败及观测。所有 14 个必测场景仍须有自动化证据。最后运行后端 unit/integration/e2e 全量测试、Ruff、BasedPyright、前端测试、TypeScript 与 lint；更新 README/API 文档。自动化测试不访问真实 LLM/MCP。
