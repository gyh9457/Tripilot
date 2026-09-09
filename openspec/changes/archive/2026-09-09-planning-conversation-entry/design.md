# Design

本变更将「规划中」从"按 `PLANNING` 过滤行程列表的 Tab"解耦为侧边栏独立的规划对话入口；列表状态 Tab 退化为「全部/已生成」；列表空态移除冗余「新建行程」按钮；侧边栏「＋ 新建行程」CTA 合并进「规划中」按钮。行为契约见 `proposal.md` 与 `specs/`。本文件仅记录 spec 不承载的**实现决策与取舍**（数值、节点 id 溯源归此处与对应 spec）。

## Decisions

### D1 「规划中」按钮复用原 CTA 的主色填充样式（不新建独立按钮组件）

- **现状**：侧边栏「＋ 新建行程」是一个主色填充 `Link` 按钮（`frontend/src/components/layout/app-sidebar.tsx`），「规划中」是普通导航 `Link`。
- **决策**：「规划中」导航项直接采用原 CTA 的主色填充按钮样式（复用其 className / 按钮组件），**不再单独保留「＋ 新建行程」`Link` 节点**。侧边栏主行动按钮即「规划中」本身。
- **落位**：「规划中」占据原 CTA 在 `<nav>` 上方的独立主按钮槽位，并从 `navItems` 移除 `planning` 键，使导航列表退化为仅「我的行程」一项（「系统设置」为底部独立菜单 `SettingsMenu`，不在 `navItems` 内，不受影响）；不得仅在 nav 列表项上加按钮样式而让顶部槽位留空。
- **选中态（可选）**：「规划中」按钮恒为主色填充，已等价于 spec 的"高亮"；如需无障碍语义，可加 `aria-current={active === 'planning' ? 'page' : undefined}`（不影响视觉）。
- **取舍**：避免"两个指向 `/` 的入口"的冗余；视觉上保留"开始规划"的强引导（主色填充），契合对话主干的产品定位。

### D2 选中态判定按路径 + readonly 查询参数（`useActiveNav`）

- **现状**：`useActiveNav` 当前逻辑为 `if (pathname !== '/trips') return null`，仅在 `/trips` 内依据 `filter=PLANNING` 判规划中高亮——在 `/` 与 `/conversations/*` 恒返回 `null`（即对话视图今天从不点亮「规划中」）。
- **决策**：改为按路径判定，**且必须移除 `pathname !== '/trips'` 守卫**（否则新入口路由下高亮恒为 `null`）：
  - `pathname === '/'` 或（`pathname` 匹配 `/conversations/*` 且地址栏不含 `?readonly=1`）→ 返回 `'planning'`（「规划中」高亮）；
  - `pathname === '/trips'` → 返回 `'trips'`（「我的行程」高亮）；
  - 其余 → 返回 `null`（两者皆不选中）。
- **readonly 检测**：读取对话详情页地址栏的 `readonly` 查询参数（GENERATED 行程经 `trip-card` 跳转时带 `?readonly=1`，PLANNING 行程不带）。仅当该参数缺失或非 `1` 时，对话视图判为规划中。
- **取舍**：用地址栏参数而非会话状态判定，避免引入会话状态订阅；与既有 `trip-card` 的 readonly 跳转约定一致，实现成本低。

### D3 遗留 `?filter=PLANNING` 链接静默回退 ALL

- **决策**：`parseFilter` 移除对 `PLANNING` 的识别；携带该参数的旧书签 / 分享链接访问列表时，静默回退为「全部」，不报错、不重定向。
- **取舍**：兼容历史链接，不做破坏性 404；与 `specs/trips-list-ui` 的"无参数或无法识别的参数回退为全部"一致。

### D4 列表状态类型收窄

- `TripStatusFilter` 由 `'ALL' | TripStatus`（`TripStatus = 'PLANNING' | 'GENERATED'`）收窄为 `'ALL' | 'GENERATED'`，即把联合类型中的 `TripStatus` 直接替换为 `'GENERATED'`；`trip-status-tabs.tsx` 的 `TABS` 常量同步改为两项（移除「规划中」项）。

### D5 stale 注释随改动清理

- 移除 / 重写失效注释：
  - `app/trips/page.tsx` 顶部"仅认 PLANNING / GENERATED" → 改为"仅认 ALL / GENERATED"；
  - `trip-status-tabs.tsx`"仅三标签" → 去除（或改为"仅两标签"）；
  - `trips/new/page.tsx`"入口在侧边栏「＋ 新建行程」与列表空态按钮" → 去除（`/new` → `/` 重定向保留不变，仍合法，仅清注释）；
  - `app-sidebar.tsx` 删除「＋ 新建行程」CTA 时，同步移除其上方注释块（`2.3 新建行程：208×40 r10 主色填充…`）。

### D6 列表空态文案为无按钮轻量提示

- **决策**：列表在「全部/已生成」为空时仅渲染单行轻量提示文案，**不提供任何跳转按钮 / 链接**（规划入口统一走「规划中」导航项）。建议文案：`还没有行程，从「规划中」开始规划`（实现者可微调措辞，但不得重新引入跳转按钮）。
- **代码动作**：移除 `frontend/src/components/trips/trip-list.tsx` 现有的空态块（「还没有行程」+「＋ 新建行程」按钮，约 L55-67），改渲染上述单行文案。

## Out of Scope / 复用

- **复用** `conversational-input` / `conversation-flow-ui` 定义的 `ConversationInput` 形态（根路径 `/` 对话视图）：本变更不重新定义其视觉与文案，仅决定其导航入口位置。
- **后端零改动**：不新增端点、不改 `trip_status` 枚举、不动异步生成链路。
- **服务端全局续聊最近 PLANNING 会话**不在本变更范围（见 `proposal.md` Out of Scope），保持同标签页 `sessionStorage` pending 复用现状。

## 风险与核对

- 若仓库其他位置仍硬编码 `filter=PLANNING`（分享链接生成、其它测试），需同步移除。已通过 `grep` 确认引用仅 `trip-status-tabs.tsx` 与 `trips/page.tsx` 两处，本变更一并处理；测试侧废弃用例在 `tasks.md` 中清除。
- 只读详情页高亮归属依赖 D2 所依据的来源约定（见 D2「readonly 检测」）；若该约定未来变更，D2 的 readonly 检测需同步调整（单一来源，影响面可控）。
