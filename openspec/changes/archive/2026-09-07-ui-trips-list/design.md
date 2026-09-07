## Context

**当前前端形态（已核实）**：
- `frontend/src/app/trips/layout.tsx`：渲染 `<AuthGuard><Header /><main className="mx-auto max-w-6xl px-4 py-6">{children}</main></AuthGuard>`——纯顶部栏页面，**不在任何外壳内**，主内容区为居中窄栏（max-w-6xl），背景继承自全局。
- `frontend/src/components/layout/app-shell.tsx`：已存在的统一外壳，登录后渲染 `<div className="flex min-h-screen"><ConversationSidebar /><div className="flex-1 overflow-y-auto">{children}</div></div>`；**硬编码 `ConversationSidebar`（对话列表语义，w-64）**，未登录时仅渲染 `children`。
- `frontend/src/components/trips/trip-card.tsx` / `trip-item-card.tsx`：现有行程卡，通用网格卡（`grid sm:2 lg:3`），未对齐设计稿视觉；`components/trips` 内**无任何空态/加载态/错误态分发逻辑**（已 grep 确认），即这三种状态变体是净新增。
- 设计稿令牌（来自 `batch_read`）：主色 `#2C6ECB`（rgb 0.173,0.431,0.796）、浅蓝高亮底 `#E8F0FB`（rgb 0.91,0.94,0.984）、次表面 `#EFF1F4`（rgb 0.937,0.945,0.957）、中性灰文字 `#8A8F95`（rgb 0.541,0.561,0.584）、主文字 `#1B1E21`（rgb 0.106,0.118,0.129）、画板底 `#F7F9FC`（rgb 0.969,0.976,0.988）。
- **画布复测（2026-09-07，帧 `3:90`）**：页面标题 `3:103` 为 18/SemiBold/`#1B1E21`；筛选标签 `3:104`–`3:109` 为高 26、圆角 13、字号 13，选中态 `#E8F0FB` 底 + `#2C6ECB` 字 Medium，未选中 `#EFF1F4` 底 + `#8A8F95` 字 Regular，标签间距 16；四张卡片（`3:114`/`3:122`/`3:130`/`3:138`）均为 552×300，列于 x=272/856、行于 y=130/450 ⇒ **两列、列间距 32、行间距 20**；卡片 `3:114` 白底圆角 16，封面 `3:115` 为 520×150、圆角 12、内边距 16，封面文字 `3:116` 18/SemiBold/白，标题 `3:117` 16/SemiBold/`#1B1E21`，信息 `3:118` 13/Regular/`#8A8F95`，状态标签 `3:120` 72×26、圆角 13、`#E8F0FB` 底 + `#2C6ECB` 字 12/Medium。
- **画布已演进 + 原 spec 缺陷（本次修正）**：① 画布现以「新建按钮 `3:112` 120×36」替代早期记载的 `3:227` 208×40，且该按钮已按产品决策从列表页移除；② 早期 spec 把页面标题定为 14/`#8A8F95`，实为误引**侧边栏导航文字** `3:231`，页面标题应为 `3:103` 的 18/SemiBold/`#1B1E21`——实现照错误 spec 执行，是「标题又小又灰」的直接原因，本次一并修正。

**可复用原语清单（已核查 `components/ui` 与 `components/assistant-ui`）**：
- `components/ui`：`button`、`card`、`badge`、`skeleton`、`avatar` —— 本页可直接复用。
- `components/assistant-ui/elements`（assistant-ui 拷贝源码）：`thread`、`markdown-text`、`reasoning`、`follow-up-suggestions`、`tooltip-icon-button`、`attachment`、`file`、`image`、`tool-group`、`tool-fallback` —— **全部为聊天专属**，无列表/空态/错误类通用原语；本页不依赖它们，但遵循"先查后造"原则（见 D3）。

## Goals / Non-Goals

**Goals**：
- 列表页进入统一外壳框架（两栏就绪、画板底 `#F7F9FC`），不再以纯顶部栏页呈现。
- 主内容区视觉对齐设计稿：标题区（「我的行程」＋「＋ 新建行程」主按钮）＋行程卡片网格。
- 行程卡片重写为设计稿视觉（封面/标题/日期/地点/状态标签）。
- 补齐空态、加载态（骨架）、错误态三种变体，并与数据状态一一分发（单一状态呈现）。
- 实现优先复用既有原语，不重复造轮子。

**Non-Goals**：
- 不重建/重做应用级主导航侧边栏（Logo＋新建行程＋我的行程/规划中＋设置＋用户）——该侧边栏的完整还原属独立 change，本变更仅把列表页放进外壳框架、预留侧边栏槽位。
- 不抽取全局设计令牌系统（色板/字号/圆角）——属独立 change `ui-design-tokens`；本变更只内联具体数值。
- 不改动 trips 数据获取接口或新增取数逻辑；沿用既有列表接口。
- 不改动 `AppShell` 既有对话路由的默认行为（默认仍挂 `ConversationSidebar`）。

## Decisions

### D1｜设计令牌策略 → 内联具体数值，不抽全局 token

**问题**：本变更需要主色 `#2B6EBB`、高亮底 `#E8F0FB`、圆角 10/8 等具体值，但全局令牌系统已被 proposal 划给独立 change `ui-design-tokens` 拥有。现在抽还是先内联？

**结论**：本变更**内联**具体数值（Tailwind 任意值，如 `bg-[#2B6EBB]`、`rounded-[10px]`、`text-[#8A8F95]`），**不**在 `tailwind.config` / `globals.css` 新增命名令牌或主题扩展。

**备选与否决理由**：
- *备选 A：现在抽全局 token（如 `brand`、`radius-card`）*——否决。会与 `ui-design-tokens` 的归属重叠，造成两套来源；该 change 落地后本变更的数值反而要二次替换，徒增协调成本。
- *备选 B：本变更完全不用这些值、等令牌 change 再改*——否决。会令本变更无法独立交付视觉还原，违背"小步推进"原则。

**取舍**：内联值会在 `ui-design-tokens` 落地时做一次**机械替换**（把任意值改为 token 引用），范围收敛在本变更的少数组件内，可控。

### D2｜列表页进入外壳框架 → 扩展 `AppShell` 的 `sidebar` 可选槽

**问题**：spec 要求 1 说列表页"在统一应用外壳（全局侧边栏＋右侧内容区）内呈现"，但应用主导航侧边栏属独立 change、尚未存在；而现有 `AppShell` 硬编码 `ConversationSidebar`（对话列表语义），直接套会让行程页露出**错误的对话侧边栏**。

**结论**：给 `AppShell` 增加可选 `sidebar` 属性（默认 `ConversationSidebar`，保持对话路由现状）；`trips/layout.tsx` 改为 `<AppShell sidebar={null}>` 替换原 `<Header />`，主内容区背景置为 `#F7F9FC`、保留 `max-w-6xl` 居中以保证可读性。

**方案**：`AppShell` 渲染逻辑变为——登录态下 `<div className="flex min-h-screen">{sidebar ?? null}<div className="flex-1 overflow-y-auto bg-[#F7F9FC]">{children}</div></div>`；`sidebar` 缺省回退到 `ConversationSidebar`，故对话路由零改动。行程页以 `sidebar={null}` 进入同一外壳框架（两栏列布局就绪、画板底对齐），待 `ui-trips-nav`（或等效 change）落地时仅把 `sidebar={null}` 换成主导航侧边栏元素即可，**无需重构列表页**。

**备选与否决理由**：
- *备选 A：直接 `<AppShell>` 包裹行程页*——否决。会注入 `ConversationSidebar`，行程页出现错误语义的侧边栏。
- *备选 B：在 `trips/layout.tsx` 自绘一套 `flex min-h-screen` 外壳*——否决。复制 `AppShell` 结构，违背 DRY，且日后与外壳演进分叉。

**取舍（与 spec 要求 1 的对齐）**：本变更交付的"外壳"是**框架与画板底**，侧边栏槽位暂为空（`sidebar={null}`）；spec 所述"全局侧边栏"由后续独立 change 填充，不在此范围。

### D3｜状态分发与组件复用 → 先查后造，单一 `TripList` 分发器

**问题**：空态/加载态/错误态是净新增，且 spec 要求"单一状态呈现"。如何实现、是否复用既有原语？

**结论**：遵循"**实现前先核查 `components/ui` 与 `components/assistant-ui` 既有原语，复用优先、手写兜底**"的原则（用户明确要求）。核查结果已记入 Context：本页可复用 `Button`/`Card`/`Badge`/`Skeleton`；assistant-ui 聊天元素不适用；`src` 内**无**共享 EmptyState/ErrorState 组件。实现动作如下：
- 新增单一客户端组件 `TripList`，消费列表查询状态，按 `loading / error / data` 渲染**恰好一种**视图：加载中→`Skeleton` 占位网格；错误→错误提示＋「重试」按钮（复用 `Button`）；有数据→`Card` 网格（每个 `TripCard`）；无数据→空态（插画/图标＋引导文案＋「＋ 新建行程」`Button`）。单一状态保证由 `TripList` 的单一条件分支承担，不叠加。
- 空态/错误态无既有组件可复用，故各建**极简**局部组件（或内联于 `TripList`），复用 `Button` 与 lucide 图标，不引入重型依赖。
- `conversation-native-ui` 若已落地状态分发模式，本组件**对齐其写法**（同一套 loading/error 呈现基调），保持跨页一致；若无，则本组件即该模式的起点。
- assistant-ui 侧仅当需要实现图标按钮/tooltip 时再查 `tooltip-icon-button` 等；列表页主体不依赖 assistant-ui 聊天原语。

**备选与否决理由**：
- *备选 A：在 `page.tsx` 里堆 if/else 直接渲染四种状态*——否决。状态逻辑散落页面、难单测，且与既有 change 的封装风格不一致。
- *备选 B：引入第三方 empty/error 组件库*——否决。项目已有 `Button`/`Skeleton`，自建极简组件更轻，避免新增依赖。

**取舍**：新增少量薄组件（`TripList` + 空态/错误局部），但全部建立在复用原语之上，范围可控。

### D4｜行程卡片重写 → 基于 `Card`/`Badge` 的展示型组件

**问题**：现有 `TripCard` 未对齐设计稿（封面/标题/日期/地点/状态标签 + 圆角 8 + 状态标签浅蓝高亮）。如何重写且不引入数据逻辑？

**结论**：将 `TripCard` 重写为纯展示组件，结构为——顶部封面图（`rounded-[8px]`）＋ 标题（Noto Sans SC）＋ 日期区间 ＋ 地点 ＋ 状态 `Badge`（浅蓝高亮底 `bg-[#E8F0FB]`、主色文字）。以 `components/ui` 的 `Card` 为容器、`Badge` 承载状态标签，仅消费 trip 数据、不新增取数。
- 若 `trip-item-card.tsx` 与重写后职责重叠，评估后**二选一保留**，删除另一个（不顺手重构无关代码，仅清理本次制造的重复）。

**备选与否决理由**：
- *备选 A：在 `TripCard` 内手绘全部结构、不依赖 `Card`/`Badge`*——否决。放弃既有原语，违背 D3 复用原则，且状态标签样式易与设计稿漂移。

**取舍**：卡片成为受控展示件，视觉由 D1 内联值统一约束；状态标签配色明确锚定 `#E8F0FB` 高亮底。

### D5｜状态筛选标签 → 客户端筛选，只做有数据支撑的三个

**问题**：画布有四个标签（全部/规划中/已生成/已收藏），但后端 `Trip` 无收藏字段（已 grep 全仓确认无 `favorite`/`is_favorited`）。做满四个还是三个？筛选在哪一层做？

**结论**：只实现「全部 / 规划中 / 已生成」三个，对应既有 `TripStatus` 两态；筛选为**纯客户端**——`page.tsx` 持有 `activeTab` 状态，对已加载的 `trips` 做 `filter` 后交给 `TripList`，**不新增取数、不改接口**。标签视觉按 D1 内联画布复测值。

**备选与否决理由**：
- *备选 A：做满四个、收藏用前端本地状态（localStorage）*——否决。收藏数据不跨设备、与后端不一致，属臆造能力；违背 YAGNI。
- *备选 B：标签渲染但「已收藏」置灰禁用*——否决。渲染一个永远不可用的入口，徒增用户困惑与条件分支。
- *备选 C：筛选下沉到后端查询参数*——否决。行程总量小、列表已全量加载，客户端筛选零成本且无网络往返；后端改接口超出纯前端视觉变更范围。

**取舍**：与画布「四标签」存在一处已知偏差，待后端补收藏字段后由独立变更补齐；该偏差已写入 spec 非目标。

### D6｜栅格与卡片度量 → 固定两列，容器对齐 1136 内容区

**问题**：画布是固定两列 552×300（列间距 32 / 行间距 20），而现状是 `sm:2 lg:3` + `gap-4`。是否严格照搬像素？

**结论**：网格改为 `grid-cols-1 lg:grid-cols-2`、`gap-x-8`（32）/`gap-y-5`（20）；主内容区容器由 `max-w-6xl px-4`（内容 1120）调整为 `max-w-[1200px] px-8`（内容 1136），使两列卡宽恰为 552，与画布一致。小屏仍单列，保证可用。

**备选与否决理由**：
- *备选 A：保留三列响应式*——否决。与画布「两列」直接冲突，且三列下卡宽被压到约 360，封面比例失真。
- *备选 B：只改间距、保留 `max-w-6xl`*——否决。卡宽为 544 而非 552，与画布差 8px；既然要还原，就把容器一并对齐，改动仅一行且无副作用。

**取舍**：小屏（<lg）退化为单列，是画布未覆盖的响应式补充，不视为偏差。

### D7｜卡片文案派生 → 只用既有字段，不为画布臆造数据

**问题**：画布卡片有「封面文字（大阪 · 美食巡礼）」「标题（大阪 3 日美食之旅）」「信息（2026.06.10 - 06.12 · 3天2晚）」「预算（¥5,400）」，后端仅提供 `destination` / `date_range` / `preferences` / `status`。如何取值？

**结论**：封面文字取 `destination.city`，若 `preferences.interests` 非空则追加「· 首个兴趣」；标题取 `destination.city`；信息取日期区间 + 「N天N-1晚」；**预算不做**（无金额字段）。派生文案全部来自真实字段，不引入占位假数据。

**备选与否决理由**：
- *备选 A：预算由 `budget_level` 映射近似文案（如「中等预算」）*——否决。用户已明确「暂不实现，等后端字段」；映射出的文案并非真实预算，易被误读为事实。
- *备选 B：为封面文字新增后端字段*——否决。超出纯前端变更范围，且画布文案本身可由既有字段合理派生。

**取舍**：封面文字与标题都落到城市维度，略单调于画布的旅行主题文案；待后端有行程标题/主题字段后可平滑替换，无需改结构。

## Risks / Trade-offs

- **[Risk] D1 内联任意值会在 `ui-design-tokens` 落地时需机械替换** → Mitigation：值集中在本变更少数组件，替换范围可控；替换动作由 `ui-design-tokens` change 统一负责。
- **[Risk] D2 扩展 `AppShell` 触碰共享组件** → Mitigation：`sidebar` 设默认值 `ConversationSidebar`，对话路由行为零变化；仅行程页传 `null`，影响面单一。集成验证对话页仍正常挂侧边栏。
- **[Risk] D3 无共享空态/错误组件，需新增薄代码** → Mitigation：严格复用 `Button`/`Skeleton`、保持组件极简，不膨胀。
- **[Risk] 外壳画板底 `#F7F9FC` 与原 `max-w-6xl` 内容居中并存** → Mitigation：外壳提供列布局与底色，内容维持 `max-w-6xl` 居中以保证长文本可读性，二者不冲突。
- **[Risk] `AppShell` 依赖客户端登录态，首屏有短暂未确定态** → Mitigation：沿用现有 `AppShell` 的 `isLoading` 短路（未确定时仅渲染 `children`），与对话路由一致。
