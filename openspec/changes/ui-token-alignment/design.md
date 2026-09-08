## Context

现状核实（带文件:行号）：

**令牌层（根因）** — `frontend/src/app/globals.css`
- `@theme inline`（L8–66）把 `--color-*` 映射到 `--background`/`--primary` 等语义变量；`--font-sans: var(--font-geist-sans)`（L11）。
- `:root`（L68–101）仍是 shadcn 默认 oklch 令牌：`--primary: oklch(0.205 0 0)`（近黑，L75）、`--background: oklch(1 0 0)`（纯白，L69）、`--destructive: oklch(0.577 0.245 27.325)`（通用红，L83）、`--radius: 0.625rem`（L92）。
- `.dark`（L103–135）暗色变体同样为默认灰阶。

**字体（未加载）** — `frontend/src/app/layout.tsx`
- L2 `import { Geist, Geist_Mono } from "next/font/google"`；L9–17 仅加载 Geist Sans/Mono（`subsets: ["latin"]`），变量 `--font-geist-sans/-mono`。
- 设计指定字体从未加载：组件内 `font-['Noto_Sans_SC']`（trip-card.tsx:28/37/41、app-sidebar.tsx:48/63、trip-status-tabs.tsx:32）与 `font-['Inter']` 指向的字体无 `@font-face`/`next/font` 绑定，运行时回退系统默认。

**散落色值（typo/未定义/偏差）**
- `trip-list.tsx:46` 与 `:61` 重试/新建按钮 `bg-[#2B6EBB]`（应为 Ardot 主色 `#2C6ECB`，typo）；同处 `rounded-[10px]`。
- `trip-card.tsx:26` 封面渐变 `from-[#2C6ECB] to-[#1B4F8C]`——`#1B4F8C`（深蓝）不在令牌表，未定义。
- 文本主色：`trip-card.tsx:37` 与 `app-sidebar.tsx`（6 处）用 `text-[#1B1E21]`；令牌表记 `#1A1E21`（差 1 位，代码 0 处用后者）。
- `status-badge.tsx:14` 已正确用内联 Ardot 令牌 `bg-[#E8F0FB] text-[#2C6ECB]`（方向对，但仍内联而非语义令牌）。
- 用户气泡：`conversation-detail.tsx:86` `bg-primary`——因 `--primary` 为近黑，气泡呈近黑色（偏差根源；替换令牌后自动修正）。

**圆角散落** — 实测值：`rounded-[16px]`（trip-card:24 容器）、`rounded-[12px]`（:26 封面）、`rounded-[13px]`（status-badge:14、trip-list:32 skeleton 标签）、`rounded-[10px]`（trip-list:46/61、app-sidebar:48）、`rounded-[8px]`（app-sidebar:63）；语义类 `rounded-xl`（trip-list:26、thread Skeleton）、`rounded-lg`（trip-list:42/57）、`rounded-2xl`（conversation-detail:86/87 气泡）。无统一档位。

**加载态不统一（G2）** — 列表加载用 `Skeleton`（`trip-list.tsx:28–32`）；会话加载用 `animate-spin` spinner（`conversation-detail.tsx:38`、`conversation-input.tsx:143/356`、`app/conversations/[id]/page.tsx:27`、`auth-guard.tsx:21`）。同一应用两类加载语言并存。

**G1 只读视图缺口** — `conversation-detail.tsx:72–96` 仅渲染文本消息气泡（含 GENERATION_FAILED 专用气泡，L78–79），**不渲染结构化行程时间线**；标题 `text-xl font-semibold`（L70，20px）偏离设计稿 18/SemiBold。
- 时间线组件已存在：`components/trips/day-timeline.tsx`（渲染 `Day`，内嵌 `TripItemCard`），当前仅在 `conversation-input.tsx:364`（inline 生成后方案内嵌）渲染。

**G5 删除按钮闲置** — `components/trips/delete-button.tsx` 完整可用：Dialog 确认 + `api.trips.delete(tripId)`（L25）+ `router.push('/trips')`（L26）；但**当前无任何引用**（原仅详情页使用，详情页已删）。

**画布真相源现状** — `ardot-remote` 核查目标文件（`fileId 721827801420385`）：`export_variables` 返回空 `:root {}`、`fetch_variables` 返回 `variableSets:[]`、`fetch_styles` 返回 "No local shared styles"。即文件未定义本地变量/样式集合，令牌为团队库/节点直填，无法 `apply_variables` 同步；P0 须代码层手动建映射。

## Goals

- G1 建立单一 Ardot 设计令牌主题，替换 shadcn 默认令牌，根除"两套色系并存"。
- G2 修正散落 typo（`#2B6EBB`→主色）、统一文本主色（以画布核对真伪）、真正加载设计指定字体（Noto Sans SC + Inter）。
- G3 圆角收敛为统一档位、间距与标题字号对齐设计稿。
- G4 只读会话视图渲染行程时间线（G1）、补微调闭环显式入口、行程卡片加删除入口（G5）、加载态统一（G2）、清理闲置令牌。

## Non-Goals

- 不改动后端、数据模型或 API 契约（删除沿用既有 `api.trips.delete` 软删）。
- 不引入设计令牌管理库（style-dictionary 等），保持 CSS 变量 + Tailwind theme 方案。
- 不做暗色主题 Ardot 化（`.dark` 暂保留 shadcn 默认，或后续独立 change；本变更仅针对亮色设计稿）。
- 不重写组件结构与交互，仅改令牌映射、className 与必要入口挂载。
- 不决栅格宽度 token（卡宽 552/封面 520、`max-w-2xl` 会话视图 vs 列表 1200 宽度不一致）——属产品级布局决策，待产品确认，本次不覆盖（见 D10）。
- G3「需求澄清对话式总结确认」经核对已在 `conversational-input` 覆盖、仅缺独立气泡样式，本次 defer（见 proposal Impact）。

## Decisions

### D1 令牌映射落地位置与替换策略

**问题**：P0 根因是 `globals.css` 用 shadcn 默认 oklch 令牌，与 Ardot 色脱节。需把 Ardot 令牌映射进主题层，使组件 variant 与内联色统一。

**采用方案**：在 `globals.css` 的 `:root`（L68–101）直接覆写语义令牌值，**保留 shadcn 默认语义名**（`--primary`/`--background`/`--destructive`/`--border` 等），将其值从 oklch 改为 Ardot 对应色（映射见 D9 真值表）；`@theme inline`（L8–66）的映射关系不动，组件层 `bg-primary`/`bg-background`/`text-foreground` 等自动指向新值。

**为何保留语义名而非新增 Ardot 命名**：
- 不破坏 shadcn 原语（Button/Card/Badge）与 `@theme inline`（L8–66）已建立的映射，改动面最小；
- 新增一套独立命名（如 `--brand`）需同步改 `@theme inline` 与所有组件 className，风险高、收益低；
- 代价：语义名与 Ardot 概念非一一对应（如 `--background` 实为页面底色 `#F7F9FC`），通过 D9 真值表建立"语义名→Ardot 色"的唯一映射消除歧义。

**范围**：仅覆写亮色 `:root`；`.dark`（L103–135）暂不动（见 Non-Goals）。

**白名单例外**：`settings-menu.tsx` 的退出登录红 `#E5484D` 是刻意的"重实还原"非 token 决策（见审计报告 §2.2），不纳入令牌体系；实现时保留其内联值，勿被"不得出现冲突内联硬编码"规则误改。

**内联 hex 清理 pass**：方向正确但仍内联的 Ardot hex 须收口为语义 token——`status-badge` 的 `bg-[#E8F0FB] text-[#2C6ECB]` → `bg-primary-soft text-primary`；`settings-dialog` 的 `#E8F0FB`/`#EFF1F4` → `--primary-soft`/`--muted`；`generation-failure-bubble` 的 `#FBECEC`/`#D64545` → `bg-destructive-soft text-destructive`；`trip-list` 的 `bg-[#2B6EBB]`（typo）→ `bg-primary`；各处 `text-[#1B1E21]` → `text-foreground`（统一到令牌真值，真伪以 D8 为准）。

### D2 字体加载方式 + Geist 去留

**原定方案**：在 `layout.tsx` 用 `next/font/google` 额外加载 Inter（拉丁，顶替 Geist Sans 的拉丁角色）与 Noto Sans SC（中文），并桥接其 CSS 变量。

**实际落地（偏离原方案，原因记录于此）**：`next/font/google` 在本项目 Next 16.3.1 + Turbopack 下触发编译期字体拉取失败，报错 `Module not found: Can't resolve '@vercel/turbopack-next/internal/font/google/font'`；根因为 Turbopack 内置 HTTP/2 客户端缺陷（`http2 feature is not enabled`），已用 curl 验证 `fonts.googleapis.com` / `fonts.gstatic.com` 均返回 200，**非网络不可达**。故改为在 `layout.tsx` 的 `<head>` 用 `<link>` 直接引入 Google Fonts（Inter + Noto Sans SC + Geist Mono，附 `preconnect`、`display=swap`），由浏览器运行时拉取，绕开 Turbopack 的编译期拉取路径。
- 字体变量不再由 `next/font` 注入，改在 `globals.css :root` 静态定义：`--font-inter: "Inter"`、`--font-noto-sc: "Noto Sans SC"`、`--font-geist-mono: "Geist Mono", ui-monospace, SFMono-Regular, Menlo, monospace`；`@theme inline` 中 `--font-sans` / `--font-mono` 的引用链保持不变。
- 验证：`tsc --noEmit` 通过；运行时需在本地 `npm run dev` 确认不再出现 module not found、且字体生效。
- 未采用的备选：dev/build 加 `--webpack` 回退（可保留 `next/font` 的自托管与预加载优化，代价是放弃 Turbopack 速度）。

**Geist 去留**：**替换**。Geist 是项目早期默认字体，设计稿指定 Inter+Noto Sans SC；保留 Geist 作回退无收益且增加认知负担，故以 Inter 顶替 `--font-geist-sans` 变量（或改名 `--font-sans`），Geist_Mono 保留作等宽/代码场景（经同一 `<link>` 一并引入）。
- 代价：Noto Sans SC 中文字体包体积较大，改由 Google Fonts css2 仅请求常用字重（400/500/700）+ `display=swap` 控制；属已知取舍，非阻塞。

**消除内联字体 class 的无效引用**：组件 `font-['Noto_Sans_SC']`/`font-['Inter']` 指向的字面名从未定义——统一改为 `font-sans`（其令牌链为 Inter → Noto Sans SC），使"中文字用 Noto、拉丁用 Inter"的配置真正生效。

### D3 圆角档位定义

**采用方案**：将散落的 `8/10/12/13/16px` 收敛为有限档位，并在 Tailwind theme 暴露语义半径，组件改用语义类而非 `rounded-[Npx]`。
- 候选档位（以设计稿节点为准，待 D8 画布核对最终值）：
  - `radius-sm` = 8px（导航项/小元素，app-sidebar:63）
  - `radius-md` = 12px（封面/卡片内容区，trip-card:26）
  - `radius-lg` = 13px（标签/胶囊，status-badge:14、设计稿标签圆角 13）
  - `radius-xl` = 16px（卡片容器，trip-card:24）
  - `radius-btn` = 10px（主行动按钮，trip-list:46/61；**画布核对 `3:112` 新建按钮 cornerRadius=10 吻合**，新增独立档，不归入 sm）
- 实现：在 `globals.css` `@theme inline` 调整 `--radius-*`（L43–49）与 `:root --radius`（L92），使 `rounded-sm/md/lg/xl` 解析到上述档位、`rounded-btn` 暴露 10px；组件把 `rounded-[16px]`→`rounded-xl` 等。**画布核对结论**：卡片 `3:130`=16 / 封面 `3:131`=12 / 标签 `3:104`=13 / 按钮 `3:112`=10，与档位完全吻合。
- **为何收敛而非新增任意档**：设计稿本身仅用少数圆角值，散落任意像素是偏离；统一档位让"同语义容器跨页一致"（spec 要求）。

### D4 加载态统一（spinner vs Skeleton）

**采用方案**：**择 Skeleton 作为全站统一「初次/整页/列表加载」语言**，替换会话视图的 spinner。理由：
- 列表加载已用 Skeleton（`trip-list.tsx:28–32`），且 `thread.aui.tsx` 历史加载也用 Skeleton（L112–128）——Skeleton 已是主流；
- spinner（`animate-spin`）语义是"操作中反馈"（conversation-input:356 发送中、toast:164、assistant-ui 工具运行:158），与"初次加载占位"职责本可区分；
- 决策：**初次/整页/列表加载用 Skeleton；按钮内「提交中」用小型 spinner**（保留既有语义）。会话视图加载（`conversation-detail.tsx:35–41`、`app/conversations/[id]/page.tsx:27`）由 spinner 改为 Skeleton 占位。
- 代价：需为会话视图补一个 Skeleton 占位（复用现有 `Skeleton` 组件，无需新建）。

### D5 G1 只读渲染路径

**问题**：`conversation-detail.tsx`（只读会话视图）不渲染 DayTimeline，重温已生成行程只见文本气泡。

**采用方案**：在 `conversation-detail` 加载到会话数据后，**复用既有的 `DayTimeline` 组件**（`components/trips/day-timeline.tsx`，已在 `conversation-input.tsx:364` 用于 inline 方案）渲染该行程的结构化时间线。
- 数据来源：GENERATED 行程 `conversation_id` 已绑定本会话；需从会话取关联 `trip_id` → 调行程详情取 `days/items`（或后端在会话详情响应中携带关联行程结构化数据，见 Risks R4）。
- 渲染位置：文本消息区下方，仅展示、不可编辑；`readOnly` 语义沿用 `conversation-native-ui` 的 D6。
- 不渲染 composer（只读）；加载占位按 D4 由 spinner 改为 Skeleton。

### D6 G5 删除入口

**采用方案**：**直接复用既有的 `DeleteButton` 组件**（`components/trips/delete-button.tsx`，已完整实现 Dialog 确认 + `api.trips.delete` 软删 + 跳 `/trips`），挂到 `TripCard`（`components/trips/trip-card.tsx`）卡片上（如封面悬浮删除图标或卡片菜单项），使删除入口回归、无需新建组件。
- 软删：沿用 `api.trips.delete`（后端软删，前端据响应从列表移除）；与 `trips-list-ui` spec 的"确认后软删除并移除"一致。
- 不进详情页（详情页已删），落点即卡片（G5 决策）。

### D7 微调闭环入口落点

**采用方案**：在续聊模式会话视图（`conversation-input`，已可输入）提供显式「微调行程」入口（顶部工具条或消息区下方按钮），复用 `conversation-native-ui` 的规划编排（解析→确认→重新生成，其 D1 upsert / D5 SSE）。
- 不在只读视图提供（只读无输入）；微调闭环是"查看→提出修改→重新生成"的显性化，底层能力已由 `conversation-native-ui` 具备，本次仅补入口与提示文案。
- 与 G1（D5）区分：只读视图渲染时间线（看），续聊视图提供微调入口（改）。

### D8 画布节点级核对策略

**问题**：`ardot-remote` 显示目标文件无本地变量集合（`export_variables` 空、`fetch_variables`/`fetch_styles` 空），无法 `apply_variables` 同步；少数令牌真伪（`#1A1E21` vs `#1B1E21`、`#1B4F8C` 渐变深蓝、圆角档位、标题字号）需裁定。

**采用方案**：
- 主令牌集（颜色/背景/边框/错误色）以既有文档化令牌表（见 D9）为**工作真值**，直接落地；
- 存疑项（`#1A1E21`/`#1B1E21`、`#1B4F8C`、圆角档位精确值、标题字号）执行**节点级 fetch 核对**：用 `ardot-remote` 对关键节点（文本主色节点、封面渐变节点、标签/卡片节点）读取实际填充色与尺寸，以画布节点值为准；若节点级读取仍不可得，**沿用代码现状值**（如文本主色维持 `#1B1E21`）并在 design 标注"待人工画布核对"，不凭猜测改写；
- 本环境 ardot-remote 受限于无本地变量，核对以 `fetch_styles`/节点填充读取为主，必要时由用户在专家会话内目视确认。

### D9 Ardot 令牌真值表（数值溯源，供 D1/D2 映射）

**统一映射（语义名 → Ardot 色）**：

| 语义令牌 | Ardot 值 | 说明 |
|---|---|---|
| `--primary`（主色/主行动） | `#2C6ECB` | 主色蓝，替换近黑 |
| `--primary-foreground` | `#FFFFFF` | 主色上文字 |
| `--primary-soft`（浅主色/选中底） | `#E8F0FB` | 标签选中态、status-badge 底（替代原内联 `#E8F0FB`） |
| `--primary-600`（封面/渐变深蓝） | `#1E4E8C` | **画布核对**：封面 `3:131` 实测实心填充 = #1E4E8C；原 `#1B4F8C` 未出现在画布（封面为实心色/图片而非渐变），本次以画布主封面蓝 `#1E4E8C` 作为 `from-primary to-primary-600` 渐变终点 token |
| `--background`（页面底色） | `#F7F9FC` | 替换纯白 |
| `--foreground`（文本主色） | `#1B1E21`（**画布核对**：卡片标题 `3:133` 实测 = #1B1E21；对话标题 `37:110` 实测 = #1A1E21，红通道仅差 1/255，视为同一色，统一取 `#1B1E21` 与代码现状一致） | 主文本 |
| `--muted` / `--secondary` | `#EFF1F4` | 次表面 |
| `--muted-foreground`（次要文本） | `#8A8F95` | 次要文本 |
| `--border` / `--input` | `#E2E8F0` | 边框 |
| `--card` | `#FFFFFF` | 卡片白 |
| `--destructive`（错误语义） | `#D64545` | 错误红，替换通用红 |
| `--destructive-foreground` | `#FFFFFF` | |
| `--destructive-soft`（错误浅底） | `#FBECEC` | 失败气泡底（替代原内联 `#FBECEC`） |
| 闲置（待清理） | `#39404A` | 令牌表有、代码 0 引用 |

> 注：`#39404A` 在令牌表但代码无引用，按 spec「闲置令牌清理」从主题**移除**，避免令牌表与应用脱节。新增的 `--primary-soft`/`--primary-600`/`--destructive-soft` 为本次收口内联 hex 所需的语义 token（见 D1 清理 pass）。其余真伪以 D8 画布核对为准；本表即 D1 覆写 `:root` 的依据。

### D10 间距与标题字号对齐（P2 间距）

**问题**：proposal P2 与 spec `app-visual-system` Purpose 均将"间距"纳入范围，但审计 §4.2/§3.2 暴露两处具体偏差未决：①`trips/layout.tsx:14` 纵向 `py-6`(24px) 是否对齐设计稿内边距 32px；②`login-form`/`register-form` 的 `CardTitle text-2xl`(24px) 与 trips 页 18/SemiBold 标题不一致。

**采用方案**（对齐设计稿规范）：
- 纵向内边距：`py-6`(24) → `py-8`(32)，使内容区纵向内边距对齐设计稿 32；其余页面纵向内边距一并目视核对。
- 登录/注册标题：`text-2xl`(24) → `text-[18px] font-semibold`（18/SemiBold），与 trips 页标题统一。
- 横向间距（卡间距 32、内容区 `px-8`=32）经审计已符合，不改动。
- 栅格宽度 token（卡宽 552/封面 520）与 `max-w-2xl`(672) vs 列表 1200 不一致：标**待产品确认、本次不决**（见 Non-Goals）。

**为何收敛而非保留差异**：设计稿栅格为固定度量（内边距 32、标题 18/SemiBold），散落偏差是偏离；对齐后"同语义布局要素跨页一致"（spec 要求）。

## Risks · Trade-offs

- **R1（D1）替换 `--primary` 影响未审计页面**：`--primary` 被多处复用（按钮、用户气泡 conversation-detail:86、链接 hover 等），改为 `#2C6ECB` 会波及所有主色语义。缓解：这正是 P0 目标（消除两套色系），影响面即收益面；未审计页面（如设置弹窗）一并受益，但需目视回归。
- **R2（D2）Noto Sans SC 体积**：中文字体包大；`<link>` 方案下不再有 `next/font` 子集化，改由 Google Fonts css2 仅请求常用字重（400/500/700）+ `display=swap` 控制，字体由浏览器运行时按需拉取。若体积不可接受，退化为仅加载 400/500。非阻塞。
- **R3（D3）圆角收敛微调视觉**：将 `10px` 按钮归入 `8px` 或保留独立档，可能改变按钮观感；以 D8 画布核对为准，优先贴合设计稿。
- **R4（D5）只读时间线数据来源**：`conversation-detail` 当前仅取会话消息，无结构化 `days/items`；需后端在会话详情响应携带关联行程结构化数据，或前端按 `trip_id` 二次拉取（`api.trips.get`）。GENERATED 行程 `conversation_id` 已绑定，可反查。范围可控。
- **R5（D8）画布核对受限**：本环境 ardot-remote 无本地变量集合，节点级核对可能不全；存疑项标注"待人工核对"而非猜测，保证可追溯。
- **R6（D10）间距/标题对齐观感变化**：纵向内边距 24→32、登录标题 24→18 会改变既有页面观感；属对齐设计稿的预期修正，非回归，但需目视回归确认无溢出/拥挤。
- **R7（D2 偏离）放弃 `next/font/google` 的代价**：改用 `<link>` 后失去 `next/font` 的自托管、自动预加载与布局偏移（CLS）优化；且字体依赖浏览器可访问 Google Fonts，离线/内网环境会静默回退系统字体——该行为符合 spec「字体缺失时回退」scenario（不报错、不呈现不可读文本）。触发原因为 Next 16.2/16.3 Turbopack 的编译期字体拉取 bug，非本 change 可修复。若后续 Next 修复该 bug，回迁 `next/font/google` **属新 change**，不在本 change 范围。
