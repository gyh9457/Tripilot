# Tasks

## 1. 依赖与类型契约

- [x] 1.1 安装 assistant-ui(Styled `Thread` 方案);包名与样式引入方式以官方文档为准,选用官方支持 React 19 / Tailwind v4 的版本;不引入 AI SDK / token 流依赖。
- [x] 1.2 在 `src/types/index.ts` 增 `ParsedRequirement` 类型,字段与后端 `ParsedRequirementOut` 对齐:`destination?`(子字段 `city,country,region?`)/ `date_range?`(子字段 `start_date,end_date`)/ `preferences`(始终返回,子字段 `interests[],budget_level,pace,accommodation_type?`,可复用既有 `Preferences` 类型)/ `travelers: string[]` / `constraints: string[]` / `must_visit: string[]` / `missing_required: string[]`;并增请求类型 `ParseRequirementRequest{ text: string }`。注意 `destination` / `date_range` 为可选(缺失时后端返回 null,对应 `missing_required` 项),回显高亮与生成禁用逻辑须据此判空。
- [x] 1.3 在 `src/lib/api.ts` 的 `trips` 命名空间增 `parse(data: ParseRequirementRequest)`,复用既有 `request` 封装(`credentials: 'include'`),路由 `POST /trips/parse` 并返回 `ParsedRequirement`;既有 `trips.create` 保持不变,作为终态生成入口。

对应 Requirement: 2、6

## 2. 客户端适配器(桥接解析接口)

- [x] 2.1 新增 `src/lib/assistant/requirement-adapter.ts`,实现 `ChatModelAdapter` 并经 `useLocalRuntime` 注入;收到用户消息时调用 `api.trips.parse`,把返回的 `ParsedRequirement` 转换为一条"解析结果"助手消息(承载结构化数据,供 UI 渲染可编辑 chip)。
- [x] 2.2 适配器语义限定为单轮解析:每次提交即一次 request/response,不维护多轮会话状态;解析失败/无法解析时以可被 UI 捕获的异常或"无法解析"信号传出,而非静默吞掉。
- [x] 2.3 在适配器模块以注释/类型标注声明"单轮解析"语义,便于后续 `multi-turn-refinement` 接入真实对话运行时时原地替换。

对应 Requirement: 2、4

## 3. 对话界面组件树(主入口)

- [x] 3.1 新增对话容器组件(如 `src/components/trips/conversation-input.tsx`),使用 assistant-ui Styled `Thread` 配合 `useLocalRuntime(MyAdapter)` 装配;用户消息由 `Thread` 内建 composer 承载并进入对话流,无需自建输入框;写代码前先读 `node_modules/next/dist/docs/` 核对 Next 16 / React 19 的 API 与文件结构差异(遵循 `frontend/AGENTS.md` 红线)。
- [x] 3.2 将 `src/app/trips/new/page.tsx` 的入口由 `TripForm` 改为该对话容器,使"新建行程"默认呈现对话式输入面、提供自然语言输入框。
- [x] 3.3 删除 `src/components/trips/trip-form.tsx`,确认无其他引用残留(既有测试随第 6 组迁移)。

对应 Requirement: 1

## 4. 解析结果回显与可编辑摘要 + 快捷场景

- [x] 4.1 实现可编辑摘要组件(如 `ParsedSummary`),以 chip 形式回显 `ParsedRequirement` 核心字段(目的地 / 日期区间 / 偏好 / travelers / constraints / must_visit),每个字段可就地编辑,编辑结果回写到待提交参数。
- [x] 4.2 `missing_required` 非空时,对应摘要项高亮并展示补全引导提示,而非硬性报错。
- [x] 4.3 提供常见旅行类型场景卡片(如亲子 / 蜜月 / 商务 / 背包),初始状态下展示,选择后把对应模板文本填入输入框以触发解析。
- [x] 4.4 高级选项(住宿类型、节奏偏好等)默认折叠收起,展开后才参与后续解析。

对应 Requirement: 3、5

## 5. 显式确认与生成提交 + 异常友好处理

- [x] 5.1 在摘要同屏提供"确认生成"入口(确认与摘要同屏、一键可达);点击后把 `ParsedRequirement` 映射为 `CreateTripRequest`(`destination` / `date_range` / `preferences` 子字段同形),调用既有 `api.trips.create`,成功后跳转详情页(沿用 `trip-form` 既有跳转行为)。
- [x] 5.2 `missing_required` 非空时禁用"确认生成"并显示先补全提示,阻止提交。
- [x] 5.3 解析接口返回无法解析或调用异常时,对话面展示友好提示(如"没能理解这段需求,换种说法试试")并提供重新输入入口,不抛出原始错误堆栈。

对应 Requirement: 6、4

## 6. 测试

- [x] 6.1 删除 `src/__tests__/components/trip-form.test.tsx`,新增对话输入面组件测试:进入页面默认呈现对话输入面、提交自然语言触发解析(断言 `api.trips.parse` 被调用)。
- [x] 6.2 解析结果回显测试:mock `api.trips.parse` 返回完整 `ParsedRequirement` → 断言可编辑摘要出现;返回 `missing_required` 非空 → 断言对应项高亮与引导提示出现。
- [x] 6.3 确认生成测试:mock `api.trips.parse` 完整 + `api.trips.create` 返回 trip → 点击确认后断言 `api.trips.create` 收到正确 `CreateTripRequest` 且跳转详情页;`missing_required` 非空时断言确认按钮禁用。
- [x] 6.4 适配器单测:mock `api.trips.parse`,断言适配器将返回结构转为助手消息且为单轮语义;模拟解析失败断言错误信号被传出。
- [x] 6.5 友好处理测试:mock `api.trips.parse` 抛错或返回无法解析 → 断言界面显示友好提示与重新输入入口。
- [x] 6.6 在 `src/__tests__/lib/api.test.ts` 增 `trips.parse` 正常/异常路径断言,覆盖请求封装与路由。

对应 Requirement: 1、2、3、4、6
