## Why

「规划中」在产品的真实含义是"规划对话体验"——用户要么在续聊一段进行中的规划会话，要么在初始化一段新对话（Ardot 第二页 `37:5`「规划对话·空态」）。它是一条以对话为主干的体验，不该被建模成"按 `trip.status === PLANNING` 过滤行程列表"的那个状态 Tab。

当前实现把这两者耦合在了一起：
- 侧边栏「规划中」导航项指向 `/trips?filter=PLANNING`——一个按 PLANNING 状态过滤的行程列表；
- 该列表在「规划中」且无 PLANNING 行程时，渲染通用的空态「还没有行程」+「＋ 新建行程」按钮，点击按钮才跳到根路径对话页（`/`）进入初始输入页。

这一层"列表空态按钮 → 跳转对话"是冗余交互：用户想规划时，落点本就该是对话本身（有进行中会话则续聊、无则初始化），而非一个按行程状态过滤的列表再经按钮中转。这与 `conversation-native-ui` 的主线一致——对话是主干，列表只是已拥有行程的索引。

本变更把「规划中」从"行程状态筛选 Tab"降级为独立的"规划对话入口"，解除它与行程状态（全部/已生成/规划中）的耦合；列表状态 Tab 退化为「全部/已生成」用于浏览已拥有行程；冗余的"新建行程"按钮从列表空态移除。后端契约不变。

## What Changes

- **「规划中」成为独立的规划对话入口（不依附行程状态）**：侧边栏「规划中」导航项不再指向按 PLANNING 过滤的行程列表，而是指向规划对话视图（根路径对话页 `/`）。进入该视图时，复用既有的 `ConversationInput` 新建会话形态——同标签页内若存在尚未生成行程的 pending 会话则续聊该会话、否则初始化对话（Ardot 第二页 `37:5`「规划对话·空态」：品牌头像、主副标题、目的地快捷入口、常驻底部输入区）。「规划中」作为导航项在被激活时高亮，进入对话页即视为处于规划中。（续聊范围限定为同标签页内未生成行程的 pending 会话，由 `ConversationInput` 新建模式的 `sessionStorage` 行为承载；服务端最近 PLANNING 会话的全局续聊不在本变更范围——保持现状，后续若要做跨端续聊，由独立 change 处理。）
- **列表状态 Tab 退化为「全部/已生成」**：「我的行程」列表页的状态筛选标签由「全部/规划中/已生成」变为「全部/已生成」，移除「规划中」作为行程状态筛选。`visibleTrips` 仅按 `GENERATED` 过滤或不过滤（全部）。地址栏筛选参数同步收窄为 `ALL`/`GENERATED`（`PLANNING` 不再作为列表筛选值）。处于 `PLANNING` 状态的行程不单独成 Tab，仍归入「全部」展示，其卡片点击跳转对应会话（复用既有未完成行程→会话导航），规划体验由对话承载而非卡片列表。
- **列表空态移除冗余的「新建行程」按钮**：列表空态不再承载通往规划对话的「新建行程」按钮（该入口已解耦为独立的「规划中」导航项，侧边栏「＋ 新建行程」CTA 一并移除）。列表在全部/已生成为空时，仅呈现轻量空态文案，不再提供跳转对话的中间按钮。开始规划统一经由「规划中」入口进入对话视图。
- **其余不变**：「我的行程」「系统设置」等导航与列表卡片网格、加载骨架、错误态维持现状；侧边栏的"开始规划"主行动按钮由「＋ 新建行程」CTA 改为「规划中」导航项本身（保留主色填充按钮样式），单一入口即唯一规划入口。

## Capabilities

### Modified Capabilities

- `app-sidebar-ui`：
  - 「规划中」导航项的目标由 `/trips?filter=PLANNING`（按 PLANNING 过滤的列表）改为规划对话视图（`/`，复用 `ConversationInput` 新建会话形态，续聊当前会话或初始化）。
  - 选中态判定随之调整：位于规划对话视图（`/` 或 `/conversations/*` 且非只读的会话）时「规划中」高亮，位于「我的行程」列表（`/trips`）时「我的行程」高亮；`?readonly=1` 的只读详情页（已完成行程回放）不高亮「规划中」；不再以 `?filter=PLANNING` 判定。
  - 移除独立的「＋ 新建行程」CTA：规划入口收敛为「规划中」单一导航项（保留原 CTA 的主色填充按钮样式，作为侧边栏主行动按钮），不再有第二个指向 `/` 的入口。
- `trips-list-ui`：
  - 「状态筛选标签」要求由「全部/规划中/已生成」改为「全部/已生成」，移除「规划中」作为行程状态筛选标签（其语义已迁至 `app-sidebar-ui` 的规划对话入口）。
  - 「列表空态」要求调整：空态不再呈现「新建行程」按钮（规划入口已解耦），仅呈现轻量空态文案。
  - 「全部」列表包含 `PLANNING` 状态行程（不隐藏），其卡片点击跳转对应会话；`PLANNING` 不作为独立筛选 Tab 暴露。

### Reused Capabilities（不改动）

- `conversational-input` / `conversation-flow-ui`：规划对话视图（当前会话续聊或初始化、空态引导、输入区三态）已由这两个 capability 定义并落地于 `conversation-input.tsx` 与 `/` 路由，本变更直接复用，不重新定义其形态与文案。

## Out of Scope

- 不改动后端契约、行程创建/异步生成/状态流订阅链路。
- 不改动 `trip_status` 枚举本身（PLANNING/GENERATED 仍是合法行程状态，仅不再作为列表筛选 Tab 暴露）。
- 不改动 Ardot 第二页（`37:5`）自身的视觉定义——其形态已由 `conversation-flow-ui` 固化，本变更仅决定它的导航入口位置。
- 不处理与本次无关的画布页（行程详情 `3:49`、系统设置 `3:199`、状态页 9/10/11/12）。
- 侧边栏原「＋ 新建行程」CTA 与「规划中」导航项曾都指向同一对话页（`/`），属重复入口。本变更**已决定合并**：移除「＋ 新建行程」CTA，「规划中」成为唯一规划入口（保留按钮样式），不再保留第二个指向 `/` 的入口。
- 服务端最近 PLANNING 会话的全局续聊（跨标签页/跨设备续聊）不在本变更范围：保持现状的 `sessionStorage` 同标签 pending 会话复用；后续若需要跨端续聊，由独立 change 处理。

## Impact

- `frontend/src/components/layout/app-sidebar.tsx`：`navItems` 中「规划中」`href` 由 `/trips?filter=PLANNING` 改为 `/`，并将原「＋ 新建行程」CTA 的 `Link` 块（主色填充按钮）迁移为「规划中」导航项自身的按钮样式，移除独立的「＋ 新建行程」CTA；`useActiveNav` 选中判定改为按路径（`/` 与 `/conversations/*` 且非 `?readonly=1` → planning，`/trips` → trips），不再读 `filter=PLANNING`。
- `frontend/src/components/trips/trip-status-tabs.tsx`：`TABS` 由「全部/规划中/已生成」改为「全部/已生成」；`TripStatusFilter` 类型收窄为 `'ALL' | 'GENERATED'`（移除 `'PLANNING'`）。
- `frontend/src/app/trips/page.tsx`：`parseFilter` 不再识别 `PLANNING`（仅 `ALL`/`GENERATED`）；移除与 `PLANNING` 筛选相关的分支；列表按 `GENERATED` 过滤或不过滤；遗留 `?filter=PLANNING` 链接静默回退 `ALL`（不报错）。
- `frontend/src/components/trips/trip-list.tsx`：空态移除「新建行程」按钮与「还没有行程」文案（或仅保留轻量空态文案，不提供跳转对话的按钮）。
- `frontend/src/__tests__/components/app-sidebar.test.tsx`：移除「新建行程按钮链接指向 /」断言（L42）；**删除**「在 `/trips?filter=PLANNING` 时高亮规划中」废弃用例（L54）；「规划中」href→`/` 且具按钮样式；位于 `/` 或 `/conversations/*`（非 `?readonly=1`）时高亮「规划中」、位于 `/trips` 时高亮「我的行程」。
- `frontend/src/__tests__/components/trip-status-tabs.test.tsx`：Tab 断言仅「全部/已生成」（移除「规划中」标签用例）。
- `frontend/src/__tests__/app/trips-page.test.tsx`：**删除**「带参直接访问 ?filter=PLANNING 高亮规划中」废弃用例（L39）；补充 `parseFilter` 不再识别 `PLANNING`、`?filter=PLANNING` 静默回退 `ALL` 不报错、PLANNING 行程归入「全部」并点击跳会话的断言。
- 代码注释随形态清理：`app/trips/page.tsx` 顶部「仅认 PLANNING / GENERATED」、`trip-status-tabs.tsx`「仅三标签」、`trips/new/page.tsx`「入口在侧边栏「＋ 新建行程」与列表空态按钮」等已失效注释随改动移除或重写。
- `openspec/specs/trips-list-ui/spec.md` 与 `openspec/specs/app-sidebar-ui/spec.md`：按上述 Modified Capabilities 更新对应 Requirement（delta 形式，随 design/tasks 一并落地）。
- 后端无改动。
