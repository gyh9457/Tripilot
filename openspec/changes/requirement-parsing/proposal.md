## Why

当前行程创建的入口只有一个表单(`components/trips/trip-form.tsx`),用户被迫自己把需求翻译成系统字段(destination / date_range / preferences)——这与"AI 旅行助手"理解自然语言、而非让用户填空的定位相反。

`async-trip-generation` 已经沉淀了一套结构化参数契约(`CreateTripRequest` / `TravelPreferences`:目的地、日期区间、兴趣、预算档位、节奏、住宿类型),并被 `TripUseCases.create_trip` 消费。缺的是"把一句话变成这份契约"的能力。新增 `requirement-parsing` 即可补上这一环,且不改动已有的生成链路。

## What Changes

- 新增后端接口 `POST /api/v1/trips/parse`:接收自然语言文本(单轮、无会话上下文),返回结构化的需求对象 `ParsedRequirement`。
- 解析由一个 LLM 调用完成,通过结构化输出(JSON Schema / function calling)约束到参数契约上,**产出的是参数对象(slot filling),不是意图标签**。
- `ParsedRequirement` 与现有 `CreateTripRequest` 保持**兼容/可映射**,使解析结果能直接喂给已有的 `trip-generation` 生成链路(无需改动生成侧)。
- **输出字段**:在现有契约(destination / date_range / preferences)基础上扩展若干高频自然语言信号(同行构成、约束、必去点等),保持与生成链路契约兼容/可映射;精确字段定义见后续 spec。
- **歧义处理**:信息不足(如只说"想去海边")时,返回结构化对象 + `missing_required` 标记,由前端在交互层引导补全,**不让 LLM 臆测默认值**。
- **无状态单轮**:`parse` 仅接收当前文本 → 参数,不接收历史消息。

## Capabilities

### New Capabilities

- `requirement-parsing`:自然语言旅行需求 → 结构化行程需求参数的抽取能力(槽位填充)。

### Modified Capabilities

(无 —— 仅新增能力;`trip-generation` 是本 change 的下游消费者,不在本 change 修改。)

## Impact

- **后端**:涉及四个层——新增一个 API 路由(presentation 层)、一个解析应用服务(application 层)、一个需求参数值对象(domain 层)、一个 LLM 解析提示词与响应 schema(infrastructure / presentation 层);复用现有 LLM 基础设施,不新增依赖。具体文件结构与类名在 design 阶段确定。
- **前端**:本 change 不涉及。解析结果契约(`ParsedRequirement`)将由前端的对话式输入能力作为消费方,但前端改造不在本 change。
- **依赖**:无新增。
- **API 行为变化**:新增 `POST /api/v1/trips/parse`(纯只读解析,不创建行程、不入队、不触发生成)。
