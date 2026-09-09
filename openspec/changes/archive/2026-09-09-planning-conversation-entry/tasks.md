# Tasks

本任务清单将 `planning-conversation-entry` 变更落到代码。所有修改仅限前端，后端零改动。

每个任务标注：目标文件（行号）、对应 spec scenario、验证方式。行号基于变更实施前的源码，施行后按需对齐。

---

## 1. 侧边栏：规划中入口解耦（D1 + D2）

对应 spec：`app-sidebar-ui` → `应用主导航侧边栏`、`导航项与行程列表视图联动`。

- [ ] **1.1 移除「＋ 新建行程」CTA，改为「规划中」主色填充按钮**
  - 文件：`frontend/src/components/layout/app-sidebar.tsx`
  - 动作：删除 L44-50 的「＋ 新建行程」`<Link>` 节点；在 `<nav>` 上方同一槽位新增「规划中」按钮——`href="/"`、复用原 CTA 的 className（`mt-5 flex h-10 w-[208px] items-center justify-center rounded-btn bg-primary font-sans text-[14px] font-medium text-white`），文本改为「规划中」，并加 `aria-current={active === 'planning' ? 'page' : undefined}`（O11）。
  - 验证：侧边栏仅一个指向 `/` 的主色填充「规划中」按钮，无「＋ 新建行程」文字。

- [ ] **1.2 从 `navItems` 移除 `planning` 键**
  - 文件：`frontend/src/components/layout/app-sidebar.tsx`
  - 动作：删除 L30（`{ key: 'planning', label: '规划中', href: '/trips?filter=PLANNING' }`），使 `navItems` 仅剩 `trips`（「我的行程」）。「系统设置」为底部 `SettingsMenu`（L82），不在 `navItems` 内，无需改动（O9）。
  - 验证：导航列表区仅渲染「我的行程」一项。

- [ ] **1.3 重写 `useActiveNav` 选中态判定**
  - 文件：`frontend/src/components/layout/app-sidebar.tsx`
  - 动作：删除 L17 的 `if (pathname !== '/trips') return null` 守卫（O6，否则对话视图恒返回 `null`）；改为：
    - `pathname === '/'` → `'planning'`
    - `pathname.startsWith('/conversations/')` 且 `searchParams.get('readonly') !== '1'` → `'planning'`（O12 具体匹配式；只读详情页不点亮）
    - `pathname === '/trips'` → `'trips'`
    - 其余 → `null`
  - 验证：位于 `/` 或 `/conversations/[id]`（非 readonly）时「规划中」高亮；位于 `/conversations/[id]?readonly=1` 或 `/trips` 时不高亮「规划中」。

---

## 2. 列表状态 Tab 收窄（D4）

对应 spec：`trips-list-ui` → `状态筛选标签呈现`、`按状态筛选卡片`、`切换回全部`。

- [ ] **2.1 收窄 `TripStatusFilter` 类型**
  - 文件：`frontend/src/components/trips/trip-status-tabs.tsx`
  - 动作：L7 由 `export type TripStatusFilter = 'ALL' | TripStatus;` 改为 `export type TripStatusFilter = 'ALL' | 'GENERATED';`；删除 L3 的 `import { TripStatus } from '@/types';`（不再使用）。
  - 验证：`TripStatusFilter` 不再含 `PLANNING` 成员，类型检查通过。

- [ ] **2.2 移除「规划中」Tab**
  - 文件：`frontend/src/components/trips/trip-status-tabs.tsx`
  - 动作：L9-13 的 `TABS` 常量删除「规划中」项（`{ value: 'PLANNING', label: '规划中', width: 'w-[80px]' }`），保留「全部」(`w-[64px]`) 与「已生成」(`w-[80px]`)。
  - 验证：标签组仅渲染「全部」「已生成」两项。

---

## 3. 列表空态去除跳转按钮（D6）

对应 spec：`trips-list-ui` → `列表空态不呈现规划入口按钮`。

- [ ] **3.1 替换空态块为无按钮轻量文案**
  - 文件：`frontend/src/components/trips/trip-list.tsx`
  - 动作：删除 L55-67 的空态块（`<Luggage>` 图标 + 「还没有行程」+ 指向 `/` 的「＋ 新建行程」`<Link><Button>`），改为仅渲染单行文案「还没有行程，从「规划中」开始规划」（实现者可微调，但不得重建跳转按钮）。
  - 删除随之失效的 import：L3 `Link`（仅空态块使用）、L4 中的 `Luggage`；**保留** `AlertCircle`（错误态 L43）与 L7 `Button`（错误态重试按钮 L45-50 仍使用），`Skeleton`（加载态）亦保留。
  - 验证：列表为空时仅显示轻量文案，无「＋ 新建行程」按钮、无指向 `/` 的链接。

---

## 4. 地址栏筛选同步（D3）

对应 spec：`trips-list-ui` → `筛选状态与地址栏同步` / `无参数或无法识别的参数回退为全部`。

- [ ] **4.1 `parseFilter` 不再识别 `PLANNING`**
  - 文件：`frontend/src/app/trips/page.tsx`
  - 动作：L15-17 由 `return raw === 'PLANNING' || raw === 'GENERATED' ? raw : 'ALL';` 改为 `return raw === 'GENERATED' ? raw : 'ALL';`（遗留 `?filter=PLANNING` 静默回退「全部」，不报错、不重定向）。
  - 验证：访问 `/trips?filter=PLANNING` 呈现全部行程、「全部」标签选中。

---

## 5. stale 注释清理（D5）

- [ ] **5.1** `frontend/src/app/trips/page.tsx` 顶部 L13-14 注释「仅认 PLANNING / GENERATED」→ 改为「仅认 ALL / GENERATED」。
- [ ] **5.2** `frontend/src/components/trips/trip-status-tabs.tsx` L6 注释「仅三标签」→ 去除或改为「仅两标签」。
- [ ] **5.3** `frontend/src/app/trips/new/page.tsx` L3 注释「新建行程的统一入口在侧边栏「＋ 新建行程」与列表空态按钮」→ 改为指向侧边栏「规划中」经根路径对话页；L4-5 的 `/new → /` 重定向保留不变。
- [ ] **5.4** `frontend/src/components/layout/app-sidebar.tsx` 删除「＋ 新建行程」CTA 时，同步移除其上方注释块 L44（`2.3 新建行程：208×40 r10 主色填充…`）。

---

## 6. 测试清理与断言更新

> 说明：以下行号对应变更前的测试文件。jsdom 组件测试在沙箱无法运行（见项目记忆），需在本地 `npx vitest run` 验证；本任务仅列出必须改写的断言。

### 6.1 `frontend/src/__tests__/components/app-sidebar.test.tsx`
- [ ] **6.1.1** 替换 `新建行程按钮链接指向 /`（L42-46）：删除「＋ 新建行程」断言；改为断言 `screen.queryByText('＋ 新建行程')` 为 `null`，且顶部「规划中」按钮 `closest('a')` 的 `href === '/'`、className 含 `bg-primary`。
- [ ] **6.1.2** 重写 `导航区含「规划中」与「我的行程」两项`（L48-52）：`我的行程` 链接 `href === '/trips'`；顶部「规划中」按钮 `href === '/'`；`queryByText('规划中')` 存在（单一入口）。
- [ ] **6.1.3** 删除 `在 /trips?filter=PLANNING 时高亮「规划中」`（L54-60）；改为 `遗留 ?filter=PLANNING 回退全部且不点亮规划中`：`navPathname='/trips'`、`navSearch='filter=PLANNING'` → 「我的行程」`aria-current=page`、「规划中」无 `aria-current`。
- [ ] **6.1.4** 重写 `不在 /trips 时两项均不高亮`（L70-76）：`navPathname='/'` → 「规划中」`aria-current=page`、「我的行程」无 `aria-current`。
- [ ] **6.1.5** 新增 `在对话详情页高亮规划中`：`navPathname='/conversations/x'` → 「规划中」`aria-current=page`；新增 `只读详情页不高亮规划中`：`navPathname='/conversations/x'`、`navSearch='readonly=1'` → 「规划中」无 `aria-current`。
- [ ] 保留有效用例：L37-40（品牌区）、L62-68（无 filter 高亮我的行程）、L78-82（用户名回退）、L84-94（设置菜单）、L96-100（不呈现会话列表项）。

### 6.2 `frontend/src/__tests__/components/trip-status-tabs.test.tsx`
- [ ] **6.2.1** 重写 `renders the three status tabs`（L7-12）：断言「全部」「已生成」存在、`queryByText('规划中')` 为 `null`。
- [ ] **6.2.2** 重写 `marks inactive tabs with muted styling`（L22-28）：以「已生成」作未选中示例（当 `value="ALL"`），断言其 className 含 `bg-muted`/`text-muted-foreground`、`aria-pressed=false`。
- [ ] 保留有效用例：L14-20（已选中态样式）、L30-35（点击上报 `GENERATED`）。

### 6.3 `frontend/src/__tests__/app/trips-page.test.tsx`
- [ ] **6.3.1** 重写 `带参直接访问 ?filter=PLANNING 高亮「规划中」`（L39-44）：改为 `遗留 ?filter=PLANNING 回退全部`：`navSearch='filter=PLANNING'` → 「全部」`aria-pressed=true`、`queryByText('规划中')` 为 `null`。
- [ ] 保留有效用例：L46-50（GENERATED 刷新保持）、L52-56（无参回退全部）、L58-62（非法值回退全部）、L64-70（切已生成同步地址栏）、L72-78（切回全部移除参数）。

---

## 7. 校验

- [ ] **7.1** `openspec validate 2026-09-09-planning-conversation-entry` 输出 `Change is valid`。
- [ ] **7.2** 前端类型检查通过（`basedpyright` / `tsc --noEmit`，`TripStatusFilter` 与 `parseFilter` 返回类型一致）。
- [ ] **7.3** 本地 `npx vitest run` 中上述三个测试文件全部通过（jsdom 组件测试需本地环境，沙箱跳过）。
