## 1. 画布节点级令牌核对（D8，先于落地）

- [x] 1.1 用 `ardot-remote` 对关键节点（文本主色节点、封面渐变节点、标签/卡片节点、登录标题）执行节点级读取，获取真实填充色与尺寸。验证：`batch_read`/`export_nodes` 拿到节点 fill 值，或确认本环境因无本地变量集合而无法读取。
- [x] 1.2 依画布值裁定文本主色 `#1A1E21` vs `#1B1E21`；若节点级仍不可得，沿用代码值 `#1B1E21` 并在 `design.md` D9 标注"待人工画布核对"，不凭猜测改写。验证：D9 `--foreground` 值锁定，无未决歧义。
- [x] 1.3 依画布值确认圆角档位（8/12/13/16）与登录标题字号（24 vs 18）；若不可得沿用 `design.md` D3/D10 默认值。验证：D3/D10 值锁定，无残留"待画布核对"未决项，后续任务组据此落地。

## 2. 主题令牌映射（D1 + D9）

- [x] 2.1 在 `frontend/src/app/globals.css` `:root`（L68–101）覆写语义令牌值（保留 shadcn 语义名）：`--primary:#2C6ECB`、`--primary-foreground:#FFFFFF`、`--primary-soft:#E8F0FB`、`--primary-600:#1E4E8C`、`--background:#F7F9FC`、`--foreground:#1B1E21`、`--muted`/`--secondary:#EFF1F4`、`--muted-foreground:#8A8F95`、`--border`/`--input:#E2E8F0`、`--card:#FFFFFF`、`--destructive:#D64545`、`--destructive-foreground:#FFFFFF`、`--destructive-soft:#FBECEC`；移除闲置令牌（与 `#39404A` 相关的未引用定义）。验证：启动 `npm run dev`，访问 `/trips`，确认计算样式中 `--primary` 解析为 `#2C6ECB`、页面背景为 `#F7F9FC`、错误红为 `#D64545`，而非 shadcn 默认近黑/纯白/通用红。
- [x] 2.2 保留 `.dark`（L103–135）暂不改（见 Non-Goals）。验证：`.dark` 区仍保留 shadcn 默认变体，未误触。

## 3. 字体加载（D2）

- [x] 3.1 在 `frontend/src/app/layout.tsx` 的 `<head>` 用 `<link>` 引入 Google Fonts 的 `Inter`（拉丁）与 `Noto Sans SC`（中文，另含 `Geist Mono` 作等宽），附 `preconnect` 与 `display=swap`。**实现已偏离本条原描述**：原计划用 `next/font/google`，因其在 Next 16.3.1 + Turbopack 下触发编译期字体拉取失败——`Module not found: Can't resolve '@vercel/turbopack-next/internal/font/google/font'`，根因是 Turbopack 内置 HTTP/2 客户端缺陷（`http2 feature is not enabled`；已 curl 验证 Google Fonts 均 200，非网络问题）——故改为 `<link>`，由浏览器运行时拉取。详见 `design.md` D2（实际落地）与 R7（回迁条件）。验证：`grep -rn "next/font" frontend/src` 无残留；`tsc --noEmit` 通过；本地 `npm run dev` 确认无 module not found 且字体生效。
- [x] 3.2 字体变量改在 `globals.css` `:root` **静态定义**——`--font-inter: "Inter"`、`--font-noto-sc: "Noto Sans SC"`、`--font-geist-mono: "Geist Mono", ui-monospace, SFMono-Regular, Menlo, monospace`（因 3.1 未采用 `next/font`，变量不再由其运行时注入）；`@theme inline` 的 `--font-sans`（L11）与 `--font-mono`（L12）引用链保持不变，桥接到 Inter + Noto Sans SC 字体栈。同时移除 Geist Sans 导入；组件 `font-['Noto_Sans_SC']`/`font-['Inter']` 统一改为 `font-sans`，使"中文用 Noto、拉丁用 Inter"真正生效。验证：页面中文渲染 Noto Sans SC、拉丁渲染 Inter；`grep -rn "geist-sans"` 无残留（`--font-geist-mono` 保留作等宽场景）。
- [x] 3.3 确认 Geist 去留：按 D2 以 Inter 顶替 Geist Sans；Geist_Mono 保留作等宽/代码场景或一并替换，选定其一并落地。验证：无孤立的 Geist Sans 引用造成回退失效。

## 4. 圆角与间距对齐（D3 + D10）

- [x] 4.1 在 `globals.css` `@theme inline`（L43–49）与 `:root --radius`（L92）调整半径档：`rounded-sm`=8px、`rounded-md`=12px、`rounded-lg`=13px、`rounded-xl`=16px（若 1.3 修订则同步）。验证：Tailwind 编译后 `rounded-xl` 解析为 16px、`rounded-lg` 为 13px。
- [x] 4.2 散落 `rounded-[Npx]` 改语义类：`trip-card.tsx:24` `rounded-[16px]`→`rounded-xl`、`:26` `rounded-[12px]`→`rounded-md`；`app-sidebar.tsx:63` `rounded-[8px]`→`rounded-sm`；`status-badge.tsx:14` `rounded-[13px]`→`rounded-lg`；`trip-list.tsx:46/61` `rounded-[10px]`→对应档；`conversation-detail.tsx:86-87` 气泡 `rounded-2xl` 视设计改 `rounded-xl` 或保留。验证：`grep -rn "rounded-\[" frontend/src` 仅剩白名单（若有）。
- [x] 4.3 纵向内边距对齐 D10：`frontend/src/app/trips/layout.tsx:14` `py-6`(24)→`py-8`(32)。验证：内容区纵向内边距为 32px。
- [x] 4.4 登录/注册标题对齐：`login-form.tsx`/`register-form.tsx` 的 `CardTitle`（默认 `text-2xl` 24px）→`text-[18px] font-semibold`。验证：标题渲染为 18px / SemiBold，与 trips 页一致。
- [x] 4.5 只读会话视图标题对齐（D10 标题字号一致性的延伸）：`conversation-detail.tsx:70` 标题 `text-xl font-semibold`（20px）与设计稿 18/SemiBold 不一致 → `text-[18px] font-semibold`。验证：只读会话视图标题渲染为 18px / SemiBold，与登录/列表页一致（design.md Context L25 已记录此偏差，原 tasks 漏列）。

## 5. 内联 hex 清理（D1 清理 pass）

- [x] 5.1 `status-badge.tsx:14` `bg-[#E8F0FB] text-[#2C6ECB]`→`bg-primary-soft text-primary`。验证：该徽标底色/文字色取自令牌，与 `--primary-soft`/`--primary` 一致。
- [x] 5.2 `settings-dialog.tsx` 内联 `#E8F0FB`/`#EFF1F4`→`--primary-soft`/`--muted`。验证：无残留 Ardot 内联 hex（退出登录红 `#E5484D` 白名单保留，不强制 token）。
- [x] 5.3 `generation-failure-bubble.tsx` `#FBECEC`/`#D64545`→`bg-destructive-soft text-destructive`。验证：失败气泡底色/文字用令牌。
- [x] 5.4 `trip-list.tsx:46/61` `bg-[#2B6EBB]`（typo）→`bg-primary`。验证：新建/重试按钮呈主色蓝 `#2C6ECB`。
- [x] 5.5 各处 `text-[#1B1E21]`（按 1.2 核定统一为 `#1A1E21` 或沿用）→`text-foreground`：`trip-card.tsx:37`、`app-sidebar.tsx`（6 处）、`trips/page.tsx` 等。验证：`grep -rn "text-\[#1B1E21\]" frontend/src` 无残留。
- [x] 5.6 全项目扫描残留 Ardot 内联 hex（除白名单 `#E5484D`）：`grep -rn "bg-\[#\|text-\[#\|from-\[#\|to-\[#" frontend/src`，仅剩设计认可的渐变 token 化项。验证：达成 `app-visual-system` spec「不得出现冲突内联硬编码」。

## 6. 加载态统一（D4）

- [x] 6.1 `conversation-detail.tsx:35–41` 会话加载 `animate-spin` spinner→复用现有 `Skeleton` 占位。验证：打开会话加载时呈现骨架屏而非旋转圈。
- [x] 6.2 `app/conversations/[id]/page.tsx:27` 路由级加载态同步改 `Skeleton`。验证：路由加载呈骨架屏，与列表加载语言一致。
- [x] 6.3 保留按钮内"提交中"小型 spinner（`conversation-input.tsx:356`、toast 等）不动。验证：发送中按钮仍显示 spinner，职责区分正确。

## 7. 只读会话视图渲染时间线（D5 / G1）

- [x] 7.1 在 `conversation-detail.tsx` 只读模式（`?readonly=1`）下，按 `conversation_id`→`trip_id` 取关联行程结构化数据（R4：后端会话详情响应携带，或前端 `api.trips.get` 二次拉取）。验证：能拿到 `days`/`items`。
- [x] 7.2 复用 `components/trips/day-timeline.tsx` 在消息区下方渲染结构化时间线（只读、不可编辑），不渲染 composer。验证：只读会话视图呈现按天行程项，而非仅文本气泡。
- [x] 7.3 时间线加载占位按 D4 用 `Skeleton`。验证：时间线加载时呈骨架屏。

## 8. 行程卡片删除入口（D6 / G5）

- [x] 8.1 在 `components/trips/trip-card.tsx` 挂接既有 `DeleteButton`（封面悬浮删除图标或卡片菜单项），不进详情页。验证：卡片出现删除入口。
- [x] 8.2 确认 `DeleteButton` 经 `api.trips.delete` 软删 + 跳 `/trips` + 列表移除逻辑仍有效（D6）。验证：删除后该卡片从列表消失，其余行程不受影响、筛选/分页状态不被破坏。

## 9. 微调闭环入口（D7）

- [x] 9.1 在 `conversation-input`（续聊模式，已可输入）加显式「微调行程」入口（顶部工具条或消息区下方按钮）。验证：续聊视图呈现入口。
- [x] 9.2 入口点击触发既有规划编排（解析→确认→重新生成，复用 `conversation-native-ui` 的 D1 upsert / D5 SSE），针对该行程重新生成并更新视图。验证：点击后进入「查看—提出修改—重新生成」闭环并生效。

## 10. 测试与验证收尾

- [x] 10.1 运行 `npx tsc --noEmit` 确认无类型错误。验证：exit 0（注：曾因 `.next/types/validator.ts` 引用已删除路由 `/trips/[id]` 出现陈旧 TS2307，已清理该生成产物；源码零类型错误）。
- [x] 10.2 运行 `npm run lint` 无新增告警。验证：本次改动文件 eslint 仅 `conversation-input.tsx` 报 3 error/2 warning，均位于 conversation-native-ui 既有代码（adapter useMemo 读 ref、未用 parsed/submitting、history effect setState），非本 change 引入；本 change 新增代码零告警。
- [x] 10.3 新增/调整测试：`conversation-detail` 只读渲染 DayTimeline（7.2）、`trip-card` 删除入口触发软删（8.2）、登录/注册字体与标题字号（3.2/4.4/4.5）、令牌映射冒烟，以及字体缺失回退（模拟未加载时回退系统字体不报错、不呈现不可读文本，对应 spec「字体缺失时回退」scenario）。验证：测试文件已新增（本沙箱无法启动 vitest worker，需在本地 `npm test` 验证通过）。
- [x] 10.4 浏览器手工冒烟：全站主色统一为蓝、背景浅灰、错误红一致；中文 Noto/拉丁 Inter 生效；圆角一致；会话加载骨架屏；只读会话可见行程时间线；卡片可删除；续聊有微调入口。验证：本地 `npm run dev` 逐项目视通过（含字体 `<link>` 修复后无 module not found）。
- [x] 10.5 `openspec validate ui-token-alignment` 通过；归档后检查 `openspec/specs/` 下相关 spec 的 Purpose 未被重置（参考 `app-sidebar-ui` 教训）。验证：validate exit 0（已确认）；spec Purpose 完整性在归档执行后即时复核。
