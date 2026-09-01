## Context

技术约束:Next.js 16 + React 19 + Tailwind v4。

## Decisions

### 1. 对话 UI 用 assistant-ui 的 Styled Thread,经官方 CLI 以源码形式纳入仓库

- **为什么用库而非自研**:对话界面要处理消息状态、滚动、输入区、气泡、加载态等大量基础设施;自研等于把这些重做一遍,与"快速交付"目标相悖。
- **为什么选 Styled 而非 headless**:headless 提供无样式原语、灵活但需自行拼装样式;Styled 提供预置的 `Thread` 组件,开箱即用。本项目设计系统是 MVP、后续会重做,现在就投入 headless 精细定制属于过度工程;且后续 generative UI 改造在 Styled 之上同样可做(只是多一层覆盖),权衡后 Styled 当下收益最大。
- **为什么用 CLI 装源码而非引 Styled 预建包**:assistant-ui 的 Styled 预建包(`@assistant-ui/react-ui`)已弃用,官方改为 `npx assistant-ui add thread` 把组件**源码**拷进项目(shadcn registry 模式)。源码直接 import 项目当前安装的 `@assistant-ui/react`,不存在预建包捆绑旧 API 名(如已改名的 `useAssistantRuntime`)引发的版本错配;且源码在仓库内、可就地定制文案与样式。
- 取舍:接受 Styled 默认视觉以换取最短交付路径;代价是同时拉入若干当前用不上的元素源码(惰性加载,可日后裁剪)。

### 2. 自写 `ChatModelAdapter` 桥接既有解析接口,纯前端、后端不改

- **做法**:通过 `useLocalRuntime(MyAdapter)` 注入自定义适配器;适配器在收到用户消息时,调用既有 `POST /api/v1/trips/parse`,将返回的 `ParsedRequirement` 转换为一条结构化助手消息(承载可编辑摘要),由 UI 渲染为 chip。
- **为什么是"单轮解析"而非"生成式对话"**:本能力本质是 request/response 的槽位填充,不是 LLM 多轮 chat;适配器把解析结果伪装成一条助手消息回显,复用对话 UI 的展示能力,但语义上只有一轮"解析"。

### 3. 解析结果回显 + 显式确认,而非"完整即自动生成"

- **决策**:无论 `missing_required` 是否为空,均先回显可编辑摘要,再经用户显式确认后才生成;不采用"信息完整即自动生成"。
- **理由**:回显的目的不是"补缺"本身,而是给用户一个验证窗口——自然语言解析可能算错日期或误解意图,先纠偏再生成可避免盲信解析器直接产出错误行程;行程生成是高成本、不可逆的提交,业界普遍采用显式确认。
- 取舍:比自动生成多一个确认动作,换取安全性与可纠偏性(可编辑摘要的具体字段与高亮行为见 spec「解析结果回显为可编辑摘要并引导缺失补全」)。

