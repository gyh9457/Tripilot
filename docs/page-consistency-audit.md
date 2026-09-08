# Tripilot 前端页面一致性审计报告

> 审计范围：导航/路由一致性此前已完成（详见 2026-09-08 工作记忆）。本次聚焦**维度一 视觉/令牌一致性**与**维度二 Ardot 12 页覆盖度**。
> 方法：只读静态扫描 `frontend/src`（`*.tsx` + `globals.css`），对照 Ardot 设计令牌表（来源：项目工作记忆 / 画布 `fileId 721827801420385`）。
> 结论性质：**本报告只读，不改动任何代码**。所有修复需另行授权。

---

## 0. 一句话结论

最大的问题不是"某一页颜色写错"，而是 **Ardot 设计令牌根本没有映射到代码层的 Tailwind/shadcn 主题**（`globals.css` 用的是 shadcn 默认 oklch 值），导致全站并存"shadcn 默认色系"与"组件内联 Ardot hex"两套体系；auth / 会话页走默认色系（近黑按钮、通用红），trips / 侧边栏靠内联 hex 补漏。另有字体未真正加载、圆角尺度混乱、以及会话只读视图不渲染行程时间线等缺口。

---

## 1. 核心根因：令牌层未映射到 Ardot

`frontend/src/app/globals.css` 的 `:root` 全部是 shadcn 默认值，与 Ardot 令牌**完全不对应**：

| CSS 变量 | 当前值（shadcn 默认） | 应为（Ardot） | 影响 |
|----------|----------------------|---------------|------|
| `--primary` | `oklch(0.205 0 0)` ≈ 近黑 | `#2C6ECB` 蓝 | 所有 `<Button variant="default">`、链接 `hover:text-primary`、用户气泡 `bg-primary` 全部渲染成**近黑**，而非品牌蓝 |
| `--background` | `oklch(1 0 0)` = 白 | `#F7F9FC` 浅底 | 页面背景为纯白，非设计浅灰底 |
| `--destructive` | `oklch(0.577 0.245 27.325)` ≈ 通用红 | `#D64545` | 错误红、删除按钮红色错位 |
| `--border` | `oklch(0.922 0 0)` | `#E2E8F0` | 边框色偏灰 |
| `--muted` / `--muted-foreground` | 默认灰阶 | `#EFF1F4` / `#8A8F95` | 次级面与文字错位 |

**后果**：任何使用 shadcn 原语 variant 的组件（login / register / 会话气泡 / assistant-ui 控件）都**静默使用错误的默认色**；只有手动 `className="bg-[#2C6ECB]"` 的组件才"看起来对"。这是全站色彩不一致的总源头。

---

## 2. 维度一·颜色令牌一致性

### 2.1 已确认偏差（对照令牌表）

| 颜色 | 设计令牌 | 代码实际值 | 位置 | 性质 |
|------|----------|-----------|------|------|
| 文本主色 | `#1A1E21` | `#1B1E21` | `trip-card.tsx:37`、`app-sidebar.tsx:83`、`trips/page.tsx:65`（各 1 处用法 + 1 处注释，共 6 处） | 差 1 位，**待画布核对**谁为真相源（`#1A1E21` 在代码中 0 处出现，`#1B1E21` 一致出现） |
| 主色蓝 | `#2C6ECB` | `#2B6EBB` | `trip-list.tsx:46`、`trip-list.tsx:61`（×2） | **typo**，应为 `#2C6ECB` |
| 渐变深蓝 | （令牌表无） | `#1B4F8C` | `trip-card.tsx:26`（`from-[#2C6ECB] to-[#1B4F8C]`） | **未定义令牌**，需决策：入令牌表或改值 |
| 次级文本 | `#39404A` | 未使用 | — | **闲置令牌**：令牌表列了但代码 0 处使用 |
| shadcn `--primary` | 应=`#2C6ECB` | 近黑 | `globals.css:75` | 未映射（见 §1） |
| shadcn `--background` | 应=`#F7F9FC` | 白 | `globals.css:69` | 未映射 |
| shadcn `--destructive` | 应=`#D64545` | 通用红 | `globals.css:83` | 未映射 |

### 2.2 一致/正确用法（基线良好，勿动）

- 主色蓝 `#2C6ECB`：`app-sidebar.tsx:11`（常量）、`status-badge.tsx:14`、`trip-status-tabs.tsx:34`、`trip-card.tsx:26`（渐变起点）
- 浅主色 `#E8F0FB`：`status-badge`、`trip-status-tabs`、`app-sidebar:64/78`、`settings-dialog.tsx:32`
- 次表面 `#EFF1F4`：`trip-status-tabs`、`settings-dialog`
- 三级文本 `#8A8F95`：多处一致
- 背景 `#F7F9FC`：`trips/layout.tsx:14`
- 错误态 `#FBECEC`/`#D64545`：`generation-failure-bubble.tsx:6-7`
- 退出登录红 `#E5484D`：`settings-menu.tsx`（按"重实还原"决策，刻意不走 token，正确）

### 2.3 跨页色彩断层（最显眼的用户可见问题）

- **登录 / 注册页**：`login-form.tsx:78`、`:83`、`:52` 与 `register-form.tsx:93` 直接用 `<Button>` 默认 variant + `bg-destructive` + `hover:text-primary` → 渲染出**近黑按钮 + 通用红错误框**。
- **进 `/trips` 后**：按钮变成蓝色系（但 trip-list 是 `#2B6EBB` typo）。
- 用户体感：登录是"黑按钮站"，进去变成"蓝按钮站"——**两套色彩体系并存**。

---

## 3. 维度二·字体与排版

### 3.1 字体根本未加载（关键缺陷）

- `app/layout.tsx:2,9,14` 仅 `next/font/google` 引入 **Geist / Geist_Mono**，`globals.css` `@theme inline` 把 `--font-sans` 绑到 `--font-geist-sans`。
- 组件中大量 `font-['Noto_Sans_SC']`、`font-['Inter']`（如 `trip-card.tsx:28/37/41`、`app-sidebar.tsx:40/48/63/78/83`、`trips/page.tsx:65`）——但 **`Noto_Sans_SC` 与 `Inter` 从未被 `@font-face` / `next/font` 加载**。
- 结果：这些 class 生成 `font-family:'Noto_Sans_SC'`，浏览器找不到 → 回退系统默认。**设计指定的"中文 Noto Sans SC + 拉丁 Inter"实际未生效**，中文走系统 CJK 回退。

### 3.2 字号 / 字重（整体贴合设计，良好）

| 场景 | 代码 | 对应设计 |
|------|------|---------|
| 页面标题 | `text-[18px] font-semibold`（trips/page h1） | 18 / SemiBold ✓ |
| 卡片标题 | `text-[16px] font-semibold`（trip-card h3） | 16 / SemiBold ✓ |
| 按钮文字 | `text-[14px] font-medium`（sidebar / trip-list） | 14 / Medium ✓ |
| 导航 / 用户名 | `text-[14px] font-normal` | 14 / Regular ✓ |
| 卡片信息 | `text-[13px] font-normal` | 13 / Regular ✓ |
| 状态徽标 | `text-[12px] font-medium` | 12 / Medium ✓ |
| 品牌名 | `font-['Inter'] text-[18px] font-bold` | Inter Bold 18 ✓ |

**偏差**：登录/注册 `CardTitle` 用 `text-2xl`（24px），与 trips 页 `18px` 标题不一致；设计若统一 18/SemiBold，则登录页 24px 偏大。

---

## 4. 维度三·间距 / 圆角 / 栅格

### 4.1 圆角尺度混乱（无统一令牌）

| 圆角 | 出现位置 |
|------|----------|
| `rounded-2xl` (16px) | 会话气泡 `conversation-detail.tsx:86-87`、失败气泡 `generation-failure-bubble.tsx:26` |
| `rounded-[16px]` | `trip-card.tsx:24` |
| `rounded-[13px]` | `status-badge.tsx:14`、`trip-status-tabs`（styled）、`trip-list.tsx:32` Skeleton |
| `rounded-[12px]` | `trip-card.tsx:26` 封面 |
| `rounded-[10px]` | `app-sidebar.tsx:48` 新建按钮、`trip-list.tsx:46/61` |
| `rounded-[8px]` | `app-sidebar.tsx:63` 导航项 |
| `rounded-lg` / `rounded-md` | 生成块、错误框、shadcn dialog |

→ 8/10/12/13/16/2xl 混用，**无统一半径令牌**，应收敛为 sm/md/lg 档（可借 shadcn 已有 `--radius` 派生）。

### 4.2 间距 / 栅格

- `trips/layout.tsx:14`：`max-w-[1200px]` ✓（内容区 1200）、`px-8`=32px ✓（内边距 32）；`py-6`=24px —— 若设计"内边距 32"含纵向，则纵向偏差 8px。
- 会话视图 `conversation-input.tsx:325`：`max-w-2xl`（672px）居中 —— 与列表页 1200 宽不同上下文，可接受，但两处内容宽度不一致需产品确认是否预期。
- 卡宽 552 / 封面 520 等画布度量在代码中以 `h-[150px]` 等局部值呈现，未形成可复用栅格 token。

---

## 5. 维度四·组件复用一致性

| 模式 | 表现 | 评价 |
|------|------|------|
| shadcn 原语"原样用" | `login-form`/`register-form` 的 `<Button>`、会话气泡 `bg-primary`、assistant-ui 控件 | 受 §1 根因牵连，颜色错 |
| 内联 hex 覆盖 | `trip-list` / `app-sidebar` 给 `<Button className="bg-[#2B6EBB]">` | 绕过 variant，造成双体系；且 trip-list 是 typo 蓝 |
| 纯文本按钮 | `generation-failure-bubble` 内 `<button className="text-xs underline">` | 符合"对话式单按钮"设计，OK |
| Skeleton | `trip-list.tsx:32` 用 `<Skeleton>` | 仅列表加载用，会话页未用（见 §6 G2） |

**结论**：组件复用本身没有"该用原语却手写得乱"的严重问题，问题集中在**颜色来源不统一**（令牌 vs 内联）。修 §1 后，应逐步把内联 hex 收口为语义 token。

---

## 6. 维度五·Ardot 12 页覆盖度

| # | 设计页 | 状态 | 实现位置 | 备注 |
|---|--------|------|----------|------|
| 1 | 我的行程 `/trips` | ✅ 已落地 | `app/trips/page.tsx` + `trip-list.tsx` + `trip-card.tsx` | `/trips/new` 重定向 `/`，语义路由保留 |
| 2 | 空态 | ✅ 已落地 | `trip-list.tsx` 空态（入口已统一到 `/`） | — |
| 3 | 需求澄清 | 🟡 部分 | `conversation-input.tsx` 解析 + 离题引导 | **自动确认**，无"对话式总结气泡确认"独立态 |
| 4 | 生成进度 | ✅ 已落地 | `conversation-input.tsx` `activeGeneration` 内联 | 不跳离，符合页4 |
| 5 | 方案内嵌 | ✅ 已落地 | `conversation-input.tsx` `DayTimeline` + "查看完整行程 →" | 符合页5 |
| 6 | 微调闭环 | 🟡 部分 | 续聊 = 继续对话 | 无专门"微调"入口，靠通用 chat |
| 7 | 行程详情 `/trips/[id]` | ❌ 已删除 | 并入会话视图 | 内容由页5/页6 承载（产品决策，非缺失） |
| 8 | 系统设置展开 | ✅ 已落地 | `settings-menu.tsx` + `settings-dialog.tsx` | 近期变更落地 |
| 9 | 空态无行程 | ✅ 已落地 | `trip-list.tsx` 空态（与页2 共用） | — |
| 10 | 骨架屏 | 🟡 部分 | `trip-list.tsx` 用 `<Skeleton>`；会话页用 spinner | **加载态不一致**（spinner vs skeleton） |
| 11 | 生成失败 | ✅ 已落地 | `generation-failure-bubble.tsx` + `FailureAwareAssistantMessage` | 对话式气泡 + 行内重试，符合页11 |
| 12 | 加载失败 | 🟡 部分 | `conversation-detail.tsx` / `conversation-input.tsx` 错误文案 + 返回按钮 | 功能有，但非画布"居中图标 + 单按钮"设计 |

### 6.1 关键缺口

- **G1（既有缺口）**：只读会话视图 `conversation-detail.tsx` **只渲染文本气泡，不渲染 `DayTimeline`**。卡片对 GENERATED 行程跳 `?readonly=1` 即落此视图，"重温已生成行程"看不到行程内容。而生成时的页5 内联方案是有 DayTimeline 的——**同一份数据，inline 有、readonly 无**。
- **G2**：加载态不统一——`trip-list` 用 Skeleton，会话页用 `animate-spin` spinner。
- **G3**：需求澄清无确认气泡、微调无专门闭环 UI（若产品要求"对话式总结确认"则需补）。
- **G4**：字体未加载（见 §3.1），影响全部页面的中文观感。
- **G5（已知遗留）**：`delete-button.tsx` 现无引用（详情页删除功能失去落点），待定新位置。

---

## 7. 按严重度排序的修复建议（均待授权）

**P0 — 架构根因（一次性修全站）**
1. 将 Ardot 令牌映射到 `globals.css :root`：`--primary:#2C6ECB`、`--background:#F7F9FC`、`--destructive:#D64545`、`--border:#E2E8F0`、`--muted:#EFF1F4`、`--muted-foreground:#8A8F95` 等。→ 自动修正 auth/会话页的"近黑按钮+通用红"与用户气泡色。

**P1 — 明确偏差**
2. `trip-list.tsx:46,61`：`#2B6EBB` → `#2C6ECB`。
3. 以 Ardot 画布为准核对 `#1A1E21` vs `#1B1E21`，统一其一（当前代码全用 `#1B1E21`）。
4. `trip-card.tsx:26` 的 `#1B4F8C`：决定入令牌表或改值。
5. 字体：用 `next/font` 加载 Noto Sans SC + Inter（替换或叠加 Geist），让 `font-['Noto_Sans_SC']` 真正生效。

**P2 — 统一规范**
6. 圆角收敛为 sm/md/lg 令牌档，替换散落的 `[8|10|12|13|16]px` / `2xl`。
7. 间距对齐：确认 `py-6`(24) 是否应为 32；登录页 `text-2xl` 标题统一到 18/SemiBold。
8. 加载态统一（spinner vs Skeleton 选一，建议骨架屏）。

**P3 — 覆盖度缺口**
9. G1：只读会话视图渲染 `DayTimeline`。
10. G3：需求澄清确认气泡 / 微调闭环 UI（若产品要求）。
11. G5：`delete-button` 定新落点（会话视图 / 侧边栏）或删除组件。
12. 令牌表清理：闲置的 `#39404A` 要么用上要么移出令牌表。

---

## 8. 待画布核对项（本环境进不了专家会话画布工具）

- `#1A1E21` vs `#1B1E21`：以画布文本节点为准。
- `#1B4F8C` 是否为设计认可的渐变深蓝。
- 圆角档位、内边距 32 是否含纵向、登录页标题字号是否应为 18。
- 页3「需求澄清」是否要求独立确认气泡、页6「微调闭环」是否要求专门 UI。
