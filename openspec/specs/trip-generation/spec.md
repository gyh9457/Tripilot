# trip-generation Specification

## Purpose
Trip generation runs in the background so users are not blocked waiting for the LLM, with live status pushed to the client.

## Requirements

### Requirement: 后台异步生成行程

系统 SHALL 在后台任务中执行行程生成;成功后 SHALL 将行程 `status` 置为 `GENERATED` 并持久化生成内容,失败时 SHALL 保持 `status` 为 `PLANNING` 并在所属会话写入一条 `type=GENERATION_FAILED` 的消息(详见「生成失败写入会话消息」需求),**不将失败持久化为终态**。

#### Scenario: 生成成功

- **WHEN** 后台生成任务成功
- **THEN** 系统将行程 `status` 更新为 `GENERATED` 并保存生成的天与条目

#### Scenario: 生成失败

- **WHEN** 后台生成任务抛出异常
- **THEN** 系统将行程 `status` 保持为 `PLANNING`,并在所属会话写入一条 `type=GENERATION_FAILED` 的消息;不将失败翻为终态

### Requirement: 状态事件发布

系统 SHALL 在行程生成状态发生变化时发布可订阅的状态事件,供实时推送使用。生成失败不再触发状态跃迁事件(行程保持 `PLANNING`)。

#### Scenario: 状态跃迁发布事件

- **WHEN** 行程状态从 `PLANNING` 变为 `GENERATED`
- **THEN** 系统发布一条包含该行程标识与新状态的事件

### Requirement: 实时状态流

系统应当通过现有行程状态流端点，向已认证且拥有该行程的客户端推送既有 `status`、`progress` 事件及独立的 `activity` 事件。`status` 中的 `PLANNING` / `GENERATED` 与 `failed` 语义保持兼容；生成失败时 Trip 仍为 `PLANNING`，失败详情由所属会话的 `GENERATION_FAILED` 消息承载。`activity` 遵循 `planning-activity` 的公开协议，不改变既有无内容 `progress` 协议及其序号；只向当前运行的订阅者交付已记录的活动通知，完整历史通过只读查询恢复。流在生成完成或失败后收尾，客户端仅在完整行程通过校验并持久化后获取并展示完整 Trip。

#### Scenario: 订阅生成中的行程

- **WHEN** 客户端连接一个 `status=PLANNING` 的行程的状态流
- **THEN** 客户端立即收到当前状态与有效期内的最近进度，并持续收到后续事件

#### Scenario: 到达终态后关闭

- **WHEN** 行程状态变为 `GENERATED`
- **THEN** 系统推送终态事件后关闭连接，客户端随后获取完整 Trip

#### Scenario: 生成失败后关闭

- **WHEN** 生成失败或超时并完成失败回流
- **THEN** 系统推送失败收尾事件并关闭连接，Trip 保持 `PLANNING`；显式取消遵循既有取消状态契约，不冒充失败或生成成功

#### Scenario: 已终态的行程

- **WHEN** 客户端连接一个已处于 `GENERATED` 的行程的状态流
- **THEN** 系统立即推送当前终态事件并关闭连接

#### Scenario: 订阅权限

- **WHEN** 未认证或非行程所有者请求状态流
- **THEN** 系统沿用既有 401 或 404 拒绝规则，不泄露进度快照

#### Scenario: 活动通知与持久化历史一致

- **WHEN** 当前运行新增一条活动并通过状态流通知
- **THEN** 所属用户可通过活动历史查询取得同一运行、序号及内容的记录；未记录成功的活动不得作为可恢复通知发布

#### Scenario: 旧客户端兼容

- **WHEN** 客户端仅识别 status 和 progress
- **THEN** 原有生成状态、阶段进度和终态收尾保持可用，不要求其处理 activity

#### Scenario: 已终态回看活动

- **WHEN** 用户查看已结束运行的过程
- **THEN** 通过只读历史查询取得已记录活动和运行状态，不要求状态流保持打开，也不重新执行规划

### Requirement: 状态流访问控制

系统 SHALL 仅允许行程所有者访问其状态流。

#### Scenario: 未认证访问被拒

- **WHEN** 未认证客户端请求状态流
- **THEN** 系统返回 401

#### Scenario: 非所有者访问被拒

- **WHEN** 已认证客户端请求不属于自己的行程状态流
- **THEN** 系统返回 404,不泄露该行程的存在性

### Requirement: 生成结果的结构化校验

系统 SHALL 以单一来源的输出契约(Pydantic 模型 `TripPlan`)解析行程生成结果,该契约 SHALL 同时用于生成 prompt 中的 JSON Schema 与结果的解析校验;解析结果 SHALL 满足:`days` 为必填字段。

#### Scenario: 输出符合契约时解析成功

- **WHEN** LLM 输出符合 `TripPlan` 契约的 JSON
- **THEN** 系统解析为结构化的天与条目并用于生成行程

#### Scenario: 输出缺少 days 字段时判定为无效

- **WHEN** LLM 输出的 JSON 缺少 `days` 字段
- **THEN** 系统判定该次生成无效,并把具体校验错误纳入修正依据

### Requirement: 生成结果的业务校验

系统 SHALL 对解析后的行程执行业务校验,校验内容 SHALL 包括:天数非空、天数与行程日期区间的天数相等、每天至少包含一个条目。

#### Scenario: 天数与日期区间不符

- **WHEN** 生成结果的天数与行程日期区间的天数不相等
- **THEN** 系统判定该次生成无效,并产出指明天数不符的校验错误

#### Scenario: 某天不含任何条目

- **WHEN** 生成结果中存在不含任何条目的天
- **THEN** 系统判定该次生成无效,并产出指明该天为空的校验错误

### Requirement: 校验失败后带错误原因自我修正

系统 SHALL 在生成结果未通过校验时重新生成，且重新生成时 SHALL 把上一次的具体校验错误一并提供给模型；重试次数 SHALL 有上限（最多 2 次尝试）。重新生成 SHALL 基于上一次生成已采集的上下文（含已执行的工具结果）直接请求模型产出修正结果，不得重新进入工具调用循环（见 `agent-tool-use` 能力的「工具调用在单次生成内闭环」），以避免重复消耗工具轮次与生成耗时。重试成功后行程 `status` 置为 `GENERATED`；重试用尽仍不通过时，系统 SHALL 抛错、行程 `status` 保持 `PLANNING`，并在所属会话写入 `GENERATION_FAILED` 消息（不翻为终态）。

#### Scenario: 重试时携带错误原因

- **WHEN** 上一次生成未通过校验且仍有重试次数
- **THEN** 系统重新生成，请求中包含上一次的具体校验错误，且不再重新进入工具调用循环

#### Scenario: 重试后通过

- **WHEN** 重新生成的结果通过全部校验
- **THEN** 系统采用该结果生成行程，行程 `status` 置为 `GENERATED`

#### Scenario: 重试次数用尽仍不通过

- **WHEN** 生成结果在达到重试上限后仍未通过校验
- **THEN** 系统抛错并使行程 `status` 保持 `PLANNING`，在所属会话写入 `type=GENERATION_FAILED` 的消息并附累计校验错误；不将失败翻为终态

### Requirement: 生成重试不增加额外调用轮次

系统 SHALL 在生成成功时只执行一次生成请求,在需要重新生成时至多再执行一次。

#### Scenario: 首次即通过

- **WHEN** 首次生成结果通过全部校验
- **THEN** 系统仅执行 1 次生成请求

#### Scenario: 重试一次后通过

- **WHEN** 首次生成未通过校验、第二次通过
- **THEN** 系统共执行 2 次生成请求

### Requirement: 行程详情包含所属会话标识

系统 SHALL 在行程详情响应中包含其所属会话标识(`conversation_id`,若存在),使调用方能够据此在会话上下文中呈现行程。

#### Scenario: 返回行程所属会话

- **WHEN** 请求一个已归属会话的行程详情
- **THEN** 响应中包含其 `conversation_id`

#### Scenario: 无归属行程不含会话标识

- **WHEN** 请求一个未关联会话的行程详情
- **THEN** 响应中 `conversation_id` 为空或省略

### Requirement: 行程创建不阻塞生成

系统 SHALL 在收到有效的行程创建请求后立即返回 `status=PLANNING` 的行程,不在请求内执行生成;生成由后台任务承担(见「后台异步生成行程」需求)。

#### Scenario: 创建成功立即返回规划中

- **WHEN** 已登录用户提交有效的行程创建请求
- **THEN** 系统返回 201,行程 `status` 为 `PLANNING`,且请求不等待 LLM 生成完成

### Requirement: 行程必须归属会话

系统 SHALL 要求行程创建请求携带所属会话标识(`conversation_id`);行程与会话为 1:1 关系,行程不能脱离会话独立存在。未携带 `conversation_id` 的创建请求 SHALL 被拒绝;所指定的会话不归属该用户的创建请求 SHALL 被拒绝。

#### Scenario: 创建时归属会话

- **WHEN** 已登录用户在创建行程时指定一个其有权访问的会话
- **THEN** 系统创建行程并将其 `conversation_id` 设为该会话

#### Scenario: 未携带会话标识被拒

- **WHEN** 已登录用户创建行程但未指定 `conversation_id`
- **THEN** 系统拒绝创建行程

#### Scenario: 会话不属于该用户被拒

- **WHEN** 用户指定的会话不属于该用户
- **THEN** 系统拒绝创建行程

### Requirement: 生成失败写入会话消息

系统 SHALL 在后台生成任务失败时(含 LLM 异常、校验重试用尽等),于行程所属会话写入一条 `type=GENERATION_FAILED` 的会话消息,使失败原因与补救路径可通过对话流呈现;行程 `status` 保持 `PLANNING`。消息的 `type=GENERATION_FAILED` 中 `GENERATION_FAILED` 枚举值由本变更在 `conversation-session` 能力 ADDED 的「会话消息类型字段」需求定义,本需求引用之。行程必归属会话(见「行程必须归属会话」需求),故生成失败时总有目标会话可写入消息。

#### Scenario: 生成异常写入失败消息

- **WHEN** 后台生成因 LLM 异常失败
- **THEN** 系统在会话写入 `type=GENERATION_FAILED` 的消息,行程 `status` 保持 `PLANNING`

#### Scenario: 校验重试用尽写入失败消息

- **WHEN** 校验重试用尽仍不通过
- **THEN** 系统写入附累计校验错误的 `GENERATION_FAILED` 消息,行程 `status` 保持 `PLANNING`

### Requirement: 行程读取过滤软删除

系统 SHALL 在读取行程时过滤已软删除的行程——列表查询(`list_by_user`)仅返回 `deleted_at` 为空的行程,详情查询(`get_by_id`)对 `deleted_at` 非空的行程返回 404(如同不存在)。该读取过滤契约归属 `trip-generation` 能力的行程读取范畴,随本变更一并落地。

#### Scenario: 列表排除已软删行程

- **WHEN** 查询某用户的行程列表
- **THEN** 结果不含 `deleted_at` 非空的行程

#### Scenario: 软删行程详情返回 404

- **WHEN** 按 id 查询一个已软删(`deleted_at` 非空)的行程
- **THEN** 系统返回 404

### Requirement: 前端创建行程请求必携会话标识

系统 SHALL 在前端发起行程创建请求时携带所属会话标识（`conversation_id`），与后端「行程必须归属会话」必填约束一致；缺失或不合法时请求应在发出前被拦截，或由后端以 400 拒绝，不创建行程。

#### Scenario: 创建行程携带 conversation_id

- **WHEN** 前端通过规划编排创建行程
- **THEN** 请求体包含必填的 `conversation_id`

#### Scenario: 缺失会话标识时被拦截或拒绝

- **WHEN** 前端在缺失 `conversation_id` 的情况下尝试创建行程
- **THEN** 前端在发出前拦截请求，或后端以 400 拒绝（不创建行程）

### Requirement: 前端行程状态模型对齐两态

系统 SHALL 在前端将行程 `status` 收敛为联合类型 `'PLANNING' | 'GENERATED'`，对齐后端两态模型；状态分组、详情徽标与导航据此呈现，不出现后端未定义的第三态。

#### Scenario: 状态按两态呈现

- **WHEN** 前端读取一个行程的 `status`
- **THEN** 其值为 `PLANNING` 或 `GENERATED`，状态 UI 据此渲染（规划中 / 已生成）

### Requirement: 前端状态流终态判定为 GENERATED

系统 SHALL 在前端订阅行程状态流时以 `GENERATED` 作为终态判定：到达 `GENERATED` 后停止订阅并渲染按天方案，不再以旧状态值判定终态。

#### Scenario: 收到 GENERATED 停止订阅

- **WHEN** 前端状态流推送 `GENERATED`
- **THEN** 前端停止订阅并渲染已生成方案

### Requirement: 会话视图实时状态呈现

系统应当在会话视图订阅行程状态流，对 `PLANNING` 状态的行程显示明确的生成中指示（而非空白或仅静态徽章），并在状态到达终态（`GENERATED`）后自动更新视图，无需用户手动刷新。生成失败不通过 `status` 终态表达，而由会话中的 `GENERATION_FAILED` 消息驱动失败呈现。

本需求只约束订阅时机与状态判定；生成中的界面形态由 `conversation-flow-ui` 的「语义生成进度呈现」定义，失败态的退出由 `conversation-flow-ui` 的「生成失败退出生成态」定义。

#### Scenario: 生成中打开会话显示加载态

- **WHEN** 客户端打开 `status=PLANNING` 行程所属的会话
- **THEN** 系统显示生成中指示（如进度卡或 spinner），而非空白或仅静态徽章

#### Scenario: 收到终态后自动渲染行程

- **WHEN** 状态流推送 `GENERATED`
- **THEN** 系统停止订阅并自动渲染完整 days，不要求用户刷新

#### Scenario: 生成失败呈现失败态

- **WHEN** 行程处于 `PLANNING` 且其所属会话存在 `type=GENERATION_FAILED` 的消息
- **THEN** 系统不将失败翻为 `status` 终态，失败信息由该消息承载并据以呈现失败态

### Requirement: 生成的行程应携带每日封面图

系统 SHALL 在生成行程时为每个包含 POI 的日程尽力抽取地图服务的 POI 图片地址，作为该日封面图随行程一同持久化；抽取失败时该日封面图置为 null，不阻塞行程生成（见「图片抽取须控制调用量与耗时」的兜底）。每日行程数据 SHALL 包含封面图地址字段（命名为 `cover_image`），存储地图服务 POI 图片的可访问 URL（可为空）。行程详情 API SHALL 在每日行程对象中返回该字段。

#### Scenario: 含 POI 且可取图时获得封面图

- **WHEN** 生成结果中某日包含至少一个 POI 条目且可取得可用图片地址
- **THEN** 系统为该日抽取一个地图服务 POI 图片地址并持久化为 `cover_image`

#### Scenario: 抽取失败当日封面图为空

- **WHEN** 某日含 POI 但无可用图片地址（地图工具未返回图片字段，或被截断导致不可用）
- **THEN** 该日 `cover_image` 为 null，行程仍正常生成，不翻为失败

#### Scenario: 行程详情返回每日封面图

- **WHEN** 客户端请求一个已生成行程的详情
- **THEN** 响应中每日行程对象包含其 `cover_image` 字段（有图则为 URL，无图则为 null）

### Requirement: 生成结构化计划应包含每日图片地址字段

系统 SHALL 在生成的结构化计划中将每日封面图地址作为可选字段携带，作为进入持久化的来源；字段为空表示当日无封面图。图片地址可由 planner 直接写入计划，或由生成后处理步骤从工具结果注入计划，实现路径由 design 定稿，但计划对象 SHALL 在持久化前已携带该字段。

#### Scenario: 计划对象含可选图片字段

- **WHEN** LLM 产出（或后处理组装）每日行程计划
- **THEN** 每日行程计划对象包含可选的 `cover_image` 字段

#### Scenario: 无图时字段为空

- **WHEN** 当日无可取用的图片地址
- **THEN** 该日计划对象的 `cover_image` 为空，不报错、不阻断生成

### Requirement: 前端应稳定渲染每日封面图

系统 SHALL 以不泄露来源 Referer 的方式加载外链封面图，并对 `http` 协议的图片地址做 `https` 归一；仅当图片 URL 通过基础校验（协议为 http/https 且域名落在地图服务白名单）时才加载。（具体白名单域名与地址存储形式由 design 阶段定稿；前端 `img` 元素应提供替代文本。）

#### Scenario: 加载外链图不泄露 Referer

- **WHEN** 前端渲染一个 `cover_image` 为地图服务外链地址的日封面图
- **THEN** 发出的图片请求不携带来源页面 Referer，规避防盗链 403

#### Scenario: http 地址归一为 https

- **WHEN** `cover_image` 为 `http://` 开头的地址
- **THEN** 前端以 `https://` 变体加载，避免混合内容拦截

#### Scenario: 非法 URL 不加载

- **WHEN** `cover_image` 的协议非 http/https 或域名不在地图服务白名单
- **THEN** 前端不加载该地址

### Requirement: 缺图或加载失败应回退占位

系统 SHALL 在每日行程无封面图（`cover_image` 为空）或封面图加载失败时，回退到现有占位样式，不破坏版面。

#### Scenario: 无封面图显示占位

- **WHEN** 某日 `cover_image` 为 null
- **THEN** 前端渲染该日占位样式，不显示裂图或空白块异常

#### Scenario: 图片加载失败显示占位

- **WHEN** `cover_image` 地址返回 403/404/超时等加载失败
- **THEN** 前端切换到占位样式，不长期停留在加载态或显示裂图

### Requirement: 图片抽取须控制调用量与耗时

系统 SHALL 以「不额外发起高成本调用」为优先目标抽取封面图：优先复用生成过程中地图工具已返回的搜索结果图片字段；仅当已返回结果中无可用图片地址、且当日尚无封面图时，SHALL 允许按天做有限次定向补取（每自然日至多 1 次）作为兜底，总调用量保持可预期。本需求约束调用预算；「复用已返回结果」优先路径是否成立，以 design 阶段对地图 MCP 工具结果是否含可用图片 URL 的实测为准——实测不成立时，主路径改为生成后按关键 POI 定向补取，调用预算不变。

#### Scenario: 复用搜索结果图片不额外调用

- **WHEN** 生成过程中地图工具已返回某日 POI 的图片地址
- **THEN** 系统直接采用该地址作为 `cover_image`，不为此额外发起地图调用

#### Scenario: 已返回结果无可用图片时按日有限补取

- **WHEN** 已返回结果中无某日可用图片地址且当日尚未补取
- **THEN** 系统至多对该日发起 1 次定向补取，仍失败则该日 `cover_image` 为 null（不无限重试）

### Requirement: 生成基于所属会话的规划上下文

系统应当在生成前确认会话和行程均属于当前用户，并使用同一会话中经过筛选的相关历史、恢复的结构化需求和最新规划指令。首次生成时不得注入不存在的旧行程。历史对话、助手回复及工具返回不得提升为系统规则。

#### Scenario: 首次生成

- **WHEN** 会话首次具备完整需求并收到确认
- **THEN** 生成使用该会话的需求与相关历史，不包含旧行程基线

#### Scenario: 已有行程的定向修改

- **WHEN** 关联行程已生成，用户要求“保留第一天，第三天轻松一点”或“换掉酒店，不要修改景点”
- **THEN** 生成使用原方案作为修改基线，并参考该用户最新指令

#### Scenario: 不同用户或会话的行程不可利用

- **WHEN** 生成任务中的会话和 Trip 不属于同一用户或关联不一致
- **THEN** 系统不得读取其他会话内容，也不得据此生成

### Requirement: 相对修改保留当前方案的可用细节

系统应当向生成过程提供当前方案中足以识别每日安排和项目类别的稳定摘要。用户要求只改某一天、预算或酒店时，模型应当参考当前方案中未请求修改的部分；最终仍允许全量重新生成，不承诺字段级 patch 或完全不变。

#### Scenario: 只改第二天

- **WHEN** 用户要求“第二天不要爬山，换成室内活动”
- **THEN** 生成输入包含第二天及其他天的既有安排，并明确本轮修改范围

#### Scenario: 只改预算

- **WHEN** 用户要求“预算降低一些，其他安排不要动”
- **THEN** 生成输入包含当前预算和原有每日安排，供模型尽量维持未点名内容

### Requirement: 会话上下文不破坏生成可靠性

加入会话上下文后，系统仍应当维持现有 MCP 工具调用与结果回填、超时/限流/熔断、工具不可用时纯模型降级、结构化 `TripPlan` 校验以及校验失败的有限重试。纯模型降级也应当获得同样的会话与行程上下文；校验重试应当复用本轮已有工具结果，不重新执行完整工具循环。

#### Scenario: 工具不可用

- **WHEN** MCP 工具不可用而生成降级为纯模型
- **THEN** 模型仍获得该会话的有效上下文与当前 Trip 基线

#### Scenario: 校验失败后重试

- **WHEN** 首次生成不满足结构化或天数校验
- **THEN** 重试获得校验原因及本轮已取得的工具结果，不重新执行完整 MCP 循环

### Requirement: 语义进度事件协议

系统应当为每次行程生成提供独立的运行标识，并发布只含 `trip_id`、`run_id`、`stage`、`seq`、`occurred_at` 的进度事件。`stage` 取值为 `queued`、`started`、`gathering_information`、`generating`、`validating`、`enriching`、`saving`、`completed` 或 `failed`；`seq` 在同一运行内严格递增，`occurred_at` 为该阶段实际发生的时间。`completed` 和 `failed` 为终态。事件不得包含用户消息、Prompt、模型输出、工具参数或结果、未经校验的行程及原始异常。

#### Scenario: 正常生成

- **WHEN** 一次生成依次入队、开始处理、生成、校验、完善并保存完整行程
- **THEN** 系统依实际执行点发布相应阶段，成功持久化后才发布 `completed`

#### Scenario: 未调用地图工具

- **WHEN** 生成全程没有实际调用地图工具
- **THEN** 该运行不出现 `gathering_information`

#### Scenario: 工具失败或纯模型降级

- **WHEN** 地图工具调用失败或生成降级为纯模型
- **THEN** 后续阶段反映实际执行路径；仅工具失败或降级本身不得触发 `completed`，最终完成仍以完整校验和持久化成功为准

#### Scenario: 校验失败后重试

- **WHEN** 校验未通过且开始下一次生成尝试
- **THEN** 同一运行可在 `validating` 后再次发布 `generating`，仅全部校验与持久化成功后才发布 `completed`

#### Scenario: 安全的事件内容

- **WHEN** 用户输入或工具结果含敏感信息
- **THEN** 进度事件及为其新增的日志与观测属性只包含安全的阶段、运行、顺序、时间和结果元数据

### Requirement: 最近进度恢复与运行隔离

系统应当在有限有效期内提供每个行程最新运行的最近一次真实进度，供首次订阅、刷新和断线重连恢复。快照与实时事件并发到达、事件重复或乱序时，交付与展示不得倒退；同一行程重跑后，旧运行的迟到事件不得覆盖新运行进度。

#### Scenario: 首次订阅与重连

- **WHEN** 用户在生成途中首次订阅或断线后重连，且最近进度仍在有效期内
- **THEN** 用户收到当前运行的最近真实阶段，并继续接收后续阶段

#### Scenario: 快照与实时事件竞态

- **WHEN** 订阅建立期间同一事件同时出现在快照读取和实时通道中
- **THEN** 用户至多采用一次该事件，进度保持最新阶段

#### Scenario: 重跑后的旧事件

- **WHEN** 新运行已入队，而旧运行的进度或状态事件随后到达
- **THEN** 用户进度仍属于新运行，旧事件不能使其倒退或提前结束

#### Scenario: 终态恢复

- **WHEN** 生成已成功、失败、取消或因超时失败，且用户随后重连
- **THEN** 用户收到相应终态或既有行程状态与失败消息，不再无限等待

### Requirement: 生成操作身份与活动运行隔离

直接创建与失败重试生成请求应当携带 `Idempotency-Key` UUID；缺失或非法时返回422。轮次触发生成使用其稳定消息标识作为操作身份。相同操作标识和载荷应当返回原接纳结果，不额外生成；同标识不同载荷应当返回409 `idempotency_conflict`。同会话存在活动操作时，不同标识的新生成应当返回409 `generation_in_progress`，不得覆盖活动运行的需求；原运行结束后显式新操作应当保留所属Trip标识并产生新运行标识，不按相同输入合并。

#### Scenario: 多标签页请求同一生成

- **WHEN** 多个标签页以同一稳定标识同时创建或重试相同生成
- **THEN** 最多接纳一次生成，其余复用原结果或收到409 `operation_in_progress`，不重复处理

#### Scenario: 活动期间有意重新生成

- **WHEN** 同会话已有活动运行，用户以新标识要求生成
- **THEN** 返回409 `generation_in_progress`，原运行及需求保持有效

#### Scenario: 终态后有意重新生成相同需求

- **WHEN** 原运行已结束，用户以新标识再次提交相同需求
- **THEN** 允许按容量规则接纳新的运行，复用Trip标识，不以内容相同返回旧结果

### Requirement: 派发失败与异常中断有明确终态

任务派发失败、排队超过期限、执行超时和确认执行者退出后的中断应当具有可读取结果，不得无限显示处理中。未确认接纳的任务不得伪装成功；已经开始执行的任务不得因入队确认丢失被错误报告为未接纳。失败应当沿用 `GENERATION_FAILED` 会话消息及 `PLANNING` 行程状态，执行结果与容量释放应当一致，迟到或重复执行不得覆盖当前运行。

#### Scenario: 保存成功但派发失败

- **WHEN** 任务输入已保存而派发失败，且任务尚未开始执行
- **THEN** 显示可理解的派发失败，释放容量，保存失败消息；迟到任务不能再生成，同一操作重试不新增任务

#### Scenario: 派发响应丢失但已经执行

- **WHEN** 入队确认丢失而任务已经开始执行
- **THEN** 原操作仍被识别为已接纳，客户端可读取该运行，不新建替代运行

#### Scenario: 进度丢失后读取失败

- **WHEN** 临时进度不可用或已过期，但运行已持久化为失败、超时或中断
- **THEN** 重新进入后仍能退出生成态并查看安全失败原因，不一直等待 `GENERATED`

### Requirement: 状态订阅与后台工作生命周期独立

用户关闭页面或断开状态订阅应当释放订阅相关资源，不取消已接纳的后台工作或释放其业务活动容量。重新连接应当恢复读取已有运行状态，不触发生成。持续订阅连接故障应当有界重连，并在达到预算后提供手动恢复反馈。

#### Scenario: 生成期间离开页面

- **WHEN** 用户关闭生成页面导致订阅断开
- **THEN** 订阅资源在清理期限内释放，后台运行继续占用适当容量并完成或失败

#### Scenario: 重连读取结果

- **WHEN** 用户重新连接或重新进入同一会话
- **THEN** 读取已有运行和结果，不增加任务或实际外部请求

#### Scenario: 持续断流

- **WHEN** 订阅故障达到配置的次数或时间预算
- **THEN** 自动重连停止，界面提示手动重连或重新进入，不无限重试且不自动重新生成

### Requirement: 取消结果通过状态流与持久化查询恢复

状态事件应当支持 operation_state，区分 cancel_requested、cancelled 与已有成功及失败状态。取消确认不得伪装为 GENERATED 或 failed=true，不得写入 GENERATION_FAILED 消息。临时通知丢失时应当通过操作查询恢复内部取消结果。事件应当按运行身份隔离，旧运行的迟到进度不得覆盖后续运行。普通断流、离开页面和重连仍不得主动取消后台工作。

#### Scenario: 取消通知丢失

- **WHEN** 取消已持久化完成但状态通知丢失
- **THEN** 客户端读取操作恢复内部终态，界面维持已结束输出的状态，重新进入不得新增取消提示或恢复原运行的生成动画

#### Scenario: 旧进度迟到

- **WHEN** 已取消运行的进度晚于新运行到达
- **THEN** 该事件不能恢复旧进度或替换新运行状态
