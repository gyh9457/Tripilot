# conversation-aware-generation — Tasks

> 本计划已获用户批准并开始执行。高风险边界采用测试先行；接线与适配按小块实现后立即验证。14 个必测场景和全量回归不减少。不得自行 git commit。

## 执行记录

- 已实现服务端轮次、按用户授权的历史与 Trip 加载、确定性裁剪/脱敏、消息幂等、需求恢复、修改基线、队列快照、原生角色消息与安全数值 span 属性；前端不再提交历史或分别写入规划消息。
- 后端 unit/integration/e2e 使用 fake LLM/MCP 与本地测试数据库完成全量通过（227 passed）；前端 Vitest 全量通过（119 passed）。OpenSpec 校验通过。
- 首版限制仍为长历史裁剪与数据库/Redis 之间不保证严格 exactly-once。前端生产构建的 Turbopack 因当前环境禁止绑定端口失败；Webpack 编译通过，后续 TypeScript 检查被仓库未改动测试文件的类型错误阻断。全仓 Ruff/Lint/BasedPyright 仍有既有诊断；本变更新增核心用例与测试的定向 Ruff/BasedPyright 检查通过。
- 以下任务清单保留为设计审计项；未逐项打勾的项目不代表尚未实现。交付时以测试结果与变更差异为准。

## 依赖顺序与验收

1. 纯数据上下文与裁剪规则先落地，作为解析与生成的共同输入。
2. 会话轮次及仓储幂等落地后，前端才切换到新接口。
3. Worker/Planner/LangGraph 使用同一上下文，再验证已有工具与重试行为。
4. 全量测试和文档最后完成；不调用真实 LLM/MCP。

## 验证方式

- **高风险，测试先行**：跨用户/会话授权、消息幂等与失败恢复、历史裁剪/脱敏、旧 Trip 基线、模型消息角色、MCP 结果复用及观测内容安全。每组先确认测试因目标行为缺失而失败，再实现并复测。
- **接线与适配，实现后立即验证**：HTTP schema/依赖注入、前端 API 类型和组件调用、README。按一个可观察行为完成小块修改，随即补充或更新相关测试，并运行对应测试/静态检查；不为每个机械改动单独制造失败测试。
- **最终守门**：逐项核对 14 个必测场景，运行后端和前端全量测试、类型检查、lint 与构建。测试一律使用 fake/mock LLM 和 MCP。

## 1. 确定性上下文与 Trip 摘要

- [ ] **测试先行**：在 `backend/tests/unit/application/` 覆盖普通 user/assistant 文本按 `(created_at,id)` 排序；当前 `message_id` 排除；`GENERATION_FAILED` 和固定离题回复对应轮次排除；最近 12 条/8,000 字符/单条 2,000 字符预算；不同会话消息不得混入；Trip 摘要白名单和按日均衡裁剪、首次生成无 Trip；敏感文本脱敏。
- [ ] 确认测试因缺少上下文构造行为而失败；在 domain 定义不含框架依赖的上下文值对象，在 application 实现构造器及数值统计；复测通过。
- [ ] 覆盖历史 prompt injection 文本仍处于低优先级 role 的行为。

## 2. 会话消息幂等与所有权

- [ ] **测试先行**：在 `backend/tests/integration/test_conversation_repository.py` 和用例单测覆盖按客户端 UUID 插入、同 ID 同文本只保留一条、同 ID 不同文本拒绝、并发唯一键冲突后安全读取；所有查询带当前 user ID、软删不可读。
- [ ] 确认测试因幂等与所有权行为缺失而失败；扩展 `ConversationRepository` 与 SQLModel 实现，按消息主键实现幂等插入和确定性助手消息读取，保证用户消息写入失败时不会调用解析器；复测通过。
- [ ] 运行仓储与既有会话集成测试；检查消息排序和关联 Trip 查询仍满足现有契约。

## 3. 后端需求解析与轮次用例

- [ ] **测试先行**：在 `backend/tests/unit/application/` 覆盖首轮、东京→五天两人中等预算→刷新后排除迪士尼并增加美食、跨会话/跨用户隔离、最新消息不重复、解析格式失败不覆盖累积状态与模型异常、离题连续次数、同 ID 重试及不同文本 409。
- [ ] 确认高风险用例测试失败；新增 `SubmitConversationTurnUseCase`，扩展 `RequirementExtractor` 以原生 messages 接收服务端上下文，保留首轮解析行为；将澄清/确认/离题回复生成移到后端；复测通过。
- [ ] 接线 `POST /conversations/{id}/turns` 的 FastAPI schema、依赖和错误映射；对旧 `ParseRequirementRequest.history` 明确拒绝。随后在 `backend/tests/e2e/` 覆盖响应契约、401/404/409/422、消息写入失败与解析失败后数据库状态、确认时所属 Trip 的 PLANNING 响应，并运行相关测试；使用 fake extractor/queue。

## 4. 服务端触发生成与重试

- [ ] **测试先行**：在 `backend/tests/unit/application/test_trip_use_cases.py` 覆盖首次确认只生成一次；已有 GENERATED Trip 的明确修改在 upsert 前固定原方案快照；PLANNING 在途拒绝重复生成；失败后行内重试从服务端 Trip/会话恢复；已完成轮次重试不重复入队；保存或入队失败后状态可恢复。
- [ ] 确认测试因缺少目标行为而失败；使轮次用例通过 `TripUseCases` 创建或重生成，并新增无客户端需求体的会话生成重试入口；复测通过。
- [ ] 运行新旧 Trip 用例与 e2e；核对失败消息仍按 `GENERATION_FAILED` 写入并清理，SSE 事件字段和状态语义不变。

## 5. Worker、Planner 与模型角色

- [ ] **测试先行**：在 `backend/tests/unit/infrastructure/test_requirement_parser.py` 和 `test_graph_tool_loop.py` 覆盖原生 system/assistant/user/tool 角色顺序；可信结构化需求与 Trip 摘要独立于历史；已有 Trip 的四类相对修改均能看到触发生成时的旧方案快照；首次生成不含 Trip；所有纯模型降级路径保留同一上下文。
- [ ] 确认测试因上下文与角色行为缺失而失败；更新 `JobQueue` 以传递应用层构造的纯数据快照，更新 `ItineraryPlanner` 接口、Worker 所有权复核和快照消费、`LiteLLMItineraryPlanner`、LangGraph 初始 state/messages 与纯模型降级调用；复测通过。
- [ ] 运行 graph/planner/MCP 相关测试；特别断言校验失败重试复用首轮工具结果、没有第二次 MCP 工具循环，`TripPlan` 校验和最多两次尝试不变。

## 6. 前端调用链与刷新体验

- [ ] 同步 `frontend/src/types/index.ts`、`frontend/src/lib/api.ts`、adapter 与 `conversation-input.tsx`，移除 `parsedRef` 的历史真值和重试职责；保留它仅在确有 UI 快照需要时使用。
- [ ] 完成每个前端调用小块后，立即在 `frontend/src/__tests__/lib/requirement-adapter.test.ts` 和会话组件测试覆盖：每轮只调用后端 turn、稳定 `message_id` 重试、不得发送 `history` 或分别 append/create；刷新后继续补充、已有关联 Trip 自动修改、生成失败刷新后可重试、只读视图不回归。
- [ ] 运行前端新增与既有测试，检查生成进度、失败回流、会话切换、会话失效和只读行程行为。

## 7. 安全观测与文档

- [ ] **测试先行**：在 `backend/tests/unit/infrastructure/test_observability.py` 覆盖 history_used、message_count、trip_included、truncated、character_count、redaction_count 只含 bool/int；扫描所有导出 span/event，断言 Prompt、正文、JWT、Cookie、邮箱及工具结果哨兵均不存在。
- [ ] 确认测试因缺少安全统计而失败；在现有解析/生成 span 上设置安全属性，保持 trace 传播及既有属性名称；复测通过。
- [ ] 运行观测测试；更新 `README.md` 中会话轮次、无状态 parse 兼容边界、刷新/修改/重试流程、Jaeger 可见统计与首版长对话限制。

## 8. 全量验证与交付

- [ ] 在 `backend/` 运行 `uv run pytest tests/unit/`、`uv run pytest tests/integration/`、`uv run pytest tests/e2e/`、`uv run pytest`、`uv run ruff check src tests`、`uv run basedpyright src tests`；对任何失败给出新旧归因并修复本变更引入的问题。
- [ ] 在 `frontend/` 运行 `npm test`、`npx tsc --noEmit`、`npm run lint`、`npm run build`；前端测试用 fake API，不访问真实 LLM/MCP。
- [ ] 核对 14 个必测场景逐项有测试证据；检查 diff 仅含本 change 所需文件，执行 `git status --short` 确认未提交。
- [ ] 输出改动摘要、执行过的验证命令与结果、已知 exactly-once 和长对话裁剪限制，以及下一阶段是否需要 turn/outbox 或摘要机制的建议。
