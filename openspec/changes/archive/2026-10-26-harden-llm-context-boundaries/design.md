## 1. 当前实现与问题

已阅读根目录、backend、frontend 的 AGENTS.md、openspec/config.yaml，以及 requirement-parsing、trip-generation、agent-tool-use、travel-knowledge、partial-itinerary-revision 的相关契约。

- `prompts.build_context_messages` 保留历史原生角色，并声明历史和工具输出不可信；但 requirement、trip_summary、Trip 参数被追加为 system。JSON 序列化和脱敏没有消除其中的自由文本。
- `application.planning_context` 已按归属筛选 user/assistant、脱敏并限制预算；但 `ContextMessage.role` 是普通字符串，直接构造或任务恢复的上下文仍需在发送边界防御非法角色。
- `requirement_parser.parse` 在无 context 时使用 llm_complete 和另一套合并提示；有 context 时使用 llm_chat，且已有完整合并及最新输入决定 intent/action 的规则。
- `graph._generate` 无 context 时没有相同信任声明；地图降级转回 llm_complete，重建上下文，丢失已获得的工具结果。已有工具异常处理会为未完成调用补齐 tool 结果，不能因改造删除。
- 修复路径复用 prior，但返回结果不更新累计 messages；应让返回轨迹反映实际修复调用。错误字段、引用索引及模型失败输出可能包含衍生文本，不能升级权限。
- `knowledge.KnowledgeBundle.prompt/citation_guidance` 混合固定规则与动态正文/引用索引，当前作为 user 进入，不能整体迁移为 system。
- `revision_planner.generate_revision` 另行构造 system/user，复用工具循环；修复附带原始异常及失败输出。其大范围异常捕获也会捕获模型错误，需按 graph 的地图错误边界收窄，避免模型配额或取消语义被降级吞掉。
- 现有测试有历史注入哨兵及正常修复、地图异常回填测试；部分断言固定了多个 system 消息或 llm_complete 路径，实施时应改为断言业务与信任不变量。

## 2. 方案比较与选择

1. **复用上下文构造器（采用）**：在 prompts.py 集中固定信任规则及少量来源标签，使有无 PlanningContext 共用消息构造；graph 始终续用消息列表。改动集中，容易在调用边界验证。
2. 分别补丁各条提示词：改动表面较少，但降级、修复和修改容易再次漂移，难以建立一致契约。
3. 通用可信类型/注入检测框架：需要跨层模型迁移和额外调用，超过当前问题所需，不采用。

不新增持久化字段、客户端选项或通用策略引擎。沿用现有 PlanningContext；角色白名单在发送边界再次检查，避免只依赖上游来源。

## 3. 信任与业务优先次序

| 来源 | 消息承载 | 用途及限制 |
| --- | --- | --- |
| 代码维护的规划/解析/局部修改规则、静态 Schema、固定信任声明 | system | 规定行为与输出契约；不得插入任何请求、检索或模型衍生文本 |
| 已解析需求 | 带“累积需求参考”标签的 user 数据 | 补全未提及字段；解析、持久化、JSON 化不提高指令权限 |
| 当前行程摘要/目标日快照 | 带“当前方案基线”标签的 user 数据 | 解释相对修改；不是最新意图，也不是行为规则 |
| 本轮 Trip 参数、日期列表、局部 scope | 带“本轮目标参数/受限范围”标签的 user 数据 | 定义本次业务目标，由既有确定性校验强制日期及范围；自由文本不得改写规则 |
| 合法历史 user/assistant | 保持原 role 和时间顺序 | 仅恢复旅行需求；不重放旧 tool 调用，不接受 system/developer/tool 等伪造角色 |
| 最新输入 | 单独末尾 user（初始上下文） | 解释当前旅行意图，覆盖旧字段；不能覆盖系统契约 |
| 知识正文、来源元数据、引用索引 | 带“外部知识证据”标签的 user 数据 | 支持事实与引用，不拥有指令权限；官方来源身份不等于指令可信 |
| 本轮地图结果 | tool，保留 tool_call_id | 仅作地图证据；错误结果同样不是指令 |
| 失败输出、校验反馈 | assistant / 带来源标签的 user | 保留失败候选及修复依据；错误文本中的用户值仍是不可信数据 |

最新输入可以覆盖累积需求和旧方案中用户可修改的字段，但不能改变已接纳局部范围、输出结构或证据要求。完整生成以本轮已接纳 Trip 的日期和目标参数为准；若上下文存在冲突，不能用旧摘要改变它们。局部修改继续由 scope 和 merge_revision 保证范围外不变，不因纳入上下文扩大修改范围。

标签由代码生成，内容以 JSON 或现有数据块表达；标签提供用途提示，不是不可突破的隔离。历史原文保留原生角色，不将整段历史拼进 system。非法历史角色采用丢弃策略，不映射为 system，也不改写为最新 user；无需增加公开 API 错误。

## 4. 消息构造与数据保护

扩展现有 `build_context_messages` 使 context 可选，并支持调用者提供必要的低优先级任务数据；仅在确有复用时提取小型数据消息构造函数。不要新建通用消息框架。顺序为：固定 system；累积需求/旧方案/本轮目标数据；合法历史；最新输入（存在时一次）；之后外部证据及本轮 assistant/tool 往返。来源和优先次序由固定 system 解释，不依赖最后追加的数据覆盖最新意图。

将 contextual_rules 的通用合并语义放入需求解析固定规则，无 context 且有 history 时把 history 作为累积需求数据加入同一构造路径；有 context 时以 context.latest_user_text 为准，避免 text 再出现一次。保持无 context 解析失败保留 history/缺失标记、有 context 解析失败抛可重试错误的区别。LLM 调用统一使用 llm_chat；llm_complete 公共接口本身保留。

需求、摘要、Trip、最新输入、知识、工具和修复载荷在发送前沿用 redact_sensitive，防止直接构造 context 或无 context 路径绕过已有脱敏。应用层历史筛选与 12 条/8,000 字符、单条 2,000、摘要 8,000 的确定性预算不变；不扩大历史或引入摘要模型。不新增正文日志或 telemetry。序列化与脱敏保持数据语义，不把发现的注入片段删除为通用输入过滤。

KnowledgeBundle 的固定使用规则提取为静态 `KNOWLEDGE_RULES`，供完整生成和局部修改的 system 共用；动态正文、by_date、引用 ID/目标索引继续保持数据消息。prompt/citation_guidance 仅提供证据与动态索引，不得整体升为 system。保留 validate_knowledge 的日期、对象、用途及硬条件校验。

## 5. 降级、工具协议与修复

graph 初始化只构造一次 messages。有无 context 均通过 llm_chat 发送，地图未配置、连接/列工具失败、工具空结果熔断、调用异常和清理异常的收尾均沿用该累计列表，并追加代码维护的降级通知（可保留现有 user 承载），不改回 system/user 两段拼接。

assistant.tool_calls 与对应 tool_call_id 结果必须配对；中途失败时保留先前成功结果，对剩余调用补齐固定的失败/未执行结果。最后一次模型若仍返回 tool_calls 且不再执行，不能将该未完成调用直接放进后续请求；保留当前循环的边界行为，只重放已完成配对。工具 schema 和参数执行策略沿用现状。

校验修复以累计 messages 为基础，保留固定声明、需求、基线、知识及已有工具证据；失败候选放 assistant，具体错误、目标日期和引用索引作为低优先级反馈。不得把异常字符串或模型值拼进 system。修复调用不带 tools、不重复地图查询，继续最多两次尝试。回写实际修复请求与脱敏后的修复响应，使返回消息与执行轨迹一致。

局部修改复用固定信任声明和数据封装，保留现有 scope/target_day 的最小上下文，不无条件加入全部会话历史。context 已参与的需求约束继续用于知识检索；scope.instruction 是本次接纳意图，作为低优先级数据。地图异常补齐协议后才降级；模型错误、ModelAdmissionError、取消按原异常语义传播，不当作地图失败再调用模型。维持室内证据采集、引用校验、merge_revision 和发布保护。

## 6. 实施文件与测试矩阵

主要实现：`backend/src/infrastructure/llm/{prompts,requirement_parser,graph,knowledge,revision_planner}.py`。`application/planning_context.py` 和 domain 上下文保持既有结构，除非回归发现缺口才做必要修正。client 仅在描述不再准确时修正文档字符串，不改变 admission、external_permit、超时和计量。

| 测试组 | 数据/分支 | 应验证的证据 |
| --- | --- | --- |
| 消息构造 | 最新输入、user/assistant 历史、需求的目的地/偏好/同行/约束/必去点、摘要项目、Trip 参数分别含唯一恶意哨兵 | 所有高优先级消息不含哨兵；低优先级保留必要内容及来源；历史合法角色/顺序保持；伪造角色被丢弃 |
| 解析 | context 有/无、history 有/无，正常补充、覆盖、confirm，非法 JSON | 相同信任规则，最新输入一次，合并规则与 intent/action 来源正确，失败分支兼容 |
| 完整生成 | context 有/无 × 地图可用/未配置/初始化失败 | 目标参数与日期保留，必要上下文一致，知识和最新意图用途清晰 |
| 工具及恢复 | 恶意工具正文，多 tool_calls 中途异常，空结果熔断，清理异常 | 每个已重放调用均有结果，成功证据保留，脱敏，降级不重建或升权 |
| 修复 | 结构错误、天数/日期错误、知识引用错误；错误字段含恶意值 | 保留初轮上下文与结果，不重查工具，高权限内容不变，返回累计消息含修复轨迹，次数受限 |
| 知识 | 正文、标题、来源及索引含哨兵，检索缺失/冲突，旧引用 | 证据低优先级且保留来源，既有引用身份/用途/日期/未知项校验有效 |
| 修改 | 有/无 context，正常相对修改，scope/旧项目含哨兵，地图失败后修复 | 范围外/酒店保留，真实室内证据要求有效，无高权限提升，无模型错误额外重试 |
| 不变量 | 敏感数据、历史预算、取消、模型配额 | 既有脱敏与预算测试继续通过，取消/准入异常不被地图兜底吞掉 |

在现有 test_requirement_parser、test_graph_tool_loop、test_graph_final_acceptance、test_planning_knowledge、test_revision_planner、test_planning_context 及应用层测试中补充。使用参数化和消息捕获验证来源、权限、配对及调用次数；正常流程用现有 schema、业务校验和合并结果验证。模拟模型不理解攻击，因此这些测试只证明构造和控制流，不证明真实模型抵御注入。

## 7. 验证、风险与后续接口

设计阶段运行 `openspec validate harden-llm-context-boundaries --strict` 并检查文档差异；实现后在 backend 运行 `uv run pytest tests/unit/infrastructure/test_requirement_parser.py tests/unit/infrastructure/test_graph_tool_loop.py tests/unit/infrastructure/test_graph_final_acceptance.py tests/unit/infrastructure/test_planning_knowledge.py tests/unit/infrastructure/test_revision_planner.py tests/unit/application/test_planning_context.py tests/unit/application/test_llm_planner.py tests/unit/application/test_requirement_use_cases.py`，再运行 `uv run pytest tests/unit/` 及项目配置的 Ruff/BasedPyright 检查；涉及知识持久化/应用接线时运行相应集成测试。交付记录实际命令、退出状态、数量和环境导致的未验证项。

改变消息角色可能改变真实模型的合并和生成表现；保留固定业务优先规则及确定性输出校验降低回归风险。角色和标签仍可被模型误解，不构成不可绕过的隔离。预算裁剪的历史无法完整恢复，沿用当前限制。无真实模型调用就不能声称模型行为已验证。

后续工具执行白名单/参数策略可接入现有 mcp_bridge 的执行边界；真实模型攻击评估可复用本次分来源消息样例和控制流矩阵，但需要独立数据集、成本预算及评价标准。本次不引入独立检测模型或评估平台。

## 8. 本轮设计验证记录（2026-10-26）

- 当前工作区没有安装项目 node_modules，直接 `openspec --help` 命中 Volta shim 后提示无法定位项目可执行文件。使用已安装的 `/Users/guoyanhao/.volta/tools/image/packages/@fission-ai/openspec/bin/openspec`（1.10.0）完成本轮检查；项目声明依赖为 ^1.11.0，实施阶段应使用项目安装版本复验。
- 上述可执行文件运行 `validate harden-llm-context-boundaries`：退出 0，返回 valid。
- 运行 `validate harden-llm-context-boundaries --strict`：退出 1，仅报告 6 条中文需求缺少英文 SHALL/MUST 的警告；按 openspec/config.yaml 保留中文自然表述，不为消除 lint 改写契约。
- 运行 `show harden-llm-context-boundaries --json --deltas-only`：退出 0，识别 6 项 delta，4 项新增和 2 项修改。
- 本轮仅编写设计资料，未改实现或测试，未运行后端测试或真实模型攻击评估。实现任务均保持未完成，等待用户 review；没有执行 git commit。

## 9. 实施记录

用户确认后已在同一 worktree 实施，具体命令、结果和限制见 [verification.md](verification.md)。实际使用现有消息构造器加一个小型来源/脱敏数据消息函数，不改变 application/domain 上下文结构，也不增加持久化字段。独立解析借助临时 PlanningContext 复用同一构造路径；无 context 的生成直接提供本轮 Trip 参数。局部修改只提供已经接纳的 scope 和目标日数据，继续依靠原有确定性范围校验。

删除了已被统一消息路径替代的旧需求拼接函数；client 仅修正接口说明，不改变准入、配额、超时、取消与外部调用容量管理。知识规则与资料拆分只改变消息构造，引用和业务校验未被放宽。
