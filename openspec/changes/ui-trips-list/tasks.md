# ui-trips-list 任务清单

> **当前状态**：外壳接入（D2）与状态分发骨架（D3）已落地；本轮聚焦**主视觉还原**——修正标题、新增状态筛选标签、改为两列栅格、重写卡片视觉。
> 决策依据见 `design.md`（D1–D7），行为定义见 `specs/trips-list-ui/spec.md`。
> **复用铁律（D3）**：实现前先核查 `frontend/src/components/ui`，优先复用 `Button` / `Card` / `Badge` / `Skeleton`；无 `Tabs` 原语，筛选标签按 D5 自建极简组件。
> **范围外**（独立变更）：空态 / 骨架屏 / 错误态的视觉还原；「已收藏」标签与「预算金额」（无数据源，见 D5/D7）。

## 1. 外壳接入（D2）— 已完成

- [x] 1.1 `app-shell.tsx` 增加可选 `sidebar` 属性，默认 `<ConversationSidebar />`，对话路由零改动。
- [x] 1.2 `app/trips/layout.tsx` 改为 `<AppShell sidebar={null}>`，主内容区背景 `bg-[#F7F9FC]`。

## 2. 主内容区容器对齐（D6）

- [ ] 2.1 `app/trips/layout.tsx` 主内容区容器由 `max-w-6xl px-4` 改为 `max-w-[1200px] px-8`，使内容宽度为 1136（两列 552 + 间距 32）；验证：两列卡片实测宽度 552，与画布 `3:114` 一致。

## 3. 标题区修正（修正原 spec 误引 `3:231`）

- [ ] 3.1 `app/trips/page.tsx` 标题「我的行程」改为 `text-[18px] font-semibold text-[#1B1E21]`（Noto Sans SC），移除原 14/`#8A8F95`；验证：与设计稿 `3:103` 一致，且标题区不再呈现新建按钮。

## 4. 状态筛选标签（D5）

- [ ] 4.1 新增 `components/trips/trip-status-tabs.tsx`：渲染「全部 / 规划中 / 已生成」三标签，默认选中「全部」；选中 `#E8F0FB` 底 + `#2C6ECB` 字 Medium，未选中 `#EFF1F4` 底 + `#8A8F95` 字 Regular；尺寸高 26、圆角 13、字号 13，标签间距 16；验证：组件测试断言三标签文案、默认选中项与选中/未选中配色类名。
- [ ] 4.2 `app/trips/page.tsx` 持有 `activeTab` 状态，按 `全部 / PLANNING / GENERATED` 过滤后传给 `TripList`；验证：切换标签网格内容随之变化，不触发新的列表请求（纯客户端筛选）。

## 5. 两列栅格（D6）

- [ ] 5.1 `components/trips/trip-list.tsx` 卡片网格改为 `grid grid-cols-1 gap-x-8 gap-y-5 lg:grid-cols-2`；验证：列间距 32 / 行间距 20，与画布卡片排布一致，小屏单列。

## 6. 行程卡片重写（D4 / D7）

- [ ] 6.1 `components/trips/trip-card.tsx` 容器改为白底 `rounded-[16px]`，封面区 `h-[150px] rounded-[12px]`、距卡片四边内边距 16；验证：与设计稿 `3:114` / `3:115` 一致。
- [ ] 6.2 封面文字取 `destination.city`（`interests[0]` 存在时追加「· 兴趣」），18 / SemiBold / 白色；标题取 `destination.city`，16 / SemiBold / `#1B1E21`；验证：封面与标题文案均来自真实字段，无硬编码假数据。
- [ ] 6.3 信息行改为日期区间 + 「N天N-1晚」，13 / Regular / `#8A8F95`；验证：天数与晚数由 `date_range` 计算，与 `daysBetween` 结果一致。
- [ ] 6.4 `components/trips/status-badge.tsx` 尺寸显式化为 72×26、`rounded-[13px]`，文字色对齐画布 `#2C6ECB`；验证：与设计稿 `3:120` / `3:121` 一致，规划中/已生成均同款。
- [ ] 6.5 卡片链接保持按状态分发（PLANNING → `/conversations/{id}`，GENERATED → `?readonly=1`）；验证：既有 `trip-card.test.tsx` 两条导航断言仍通过。

## 7. 全量验证与收尾

- [ ] 7.1 `frontend/` 下 `npx tsc --noEmit` 无错；`npm run lint` 无新增告警；相关组件测试通过。
- [ ] 7.2 手工冒烟：登录 → `/trips` → 标题 18px 深色 → 三标签默认「全部」→ 切换标签筛选生效 → 两列卡片（封面 150 / 状态标签 72×26）→ 点击卡片按状态进会话。
- [ ] 7.3 （本 change 全部 review 通过后，由 `openspec archive ui-trips-list --yes` 单独执行归档，不计入实现 commit）
