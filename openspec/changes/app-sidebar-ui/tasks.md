## 1. 行程列表筛选状态上 URL

- [ ] 1.1 在 `frontend/src/app/trips/page.tsx` 用 `useSearchParams()` 读取 `filter` 参数替换 `useState<TripStatusFilter>('ALL')`：取值仅认 `PLANNING` / `GENERATED`，缺省或无法识别一律回退 `'ALL'`。验证：直接访问 `/trips?filter=PLANNING` 时「规划中」标签为选中态且只显示规划中行程；`?filter=xxx` 与无参数均显示全部。
- [ ] 1.2 切换标签时用 `router.replace()` 同步地址栏（选中「全部」时移除 `filter` 参数，而非写入 `filter=ALL`）。用 `replace` 而非 `push`，避免浏览器返回键在多个筛选间逐层回退。验证：点击标签后地址栏出现 `?filter=PLANNING`，点「全部」后参数消失。
- [ ] 1.3 为 `useSearchParams` 补 Suspense 边界：在 `frontend/src/app/trips/layout.tsx` 用 `<Suspense>` 包裹 `children`（页面已是 client component，无边界会导致预渲染阶段构建失败）。验证：`npm run build` 不出现 "useSearchParams should be wrapped in a suspense boundary"。
- [ ] 1.4 补齐 4 条筛选场景的测试：切换同步地址栏、带参直接访问、刷新后保持（以参数重渲染模拟）、无参与非法值回退全部。验证：`npx vitest run src/__tests__/components/trip-status-tabs.test.tsx` 通过。

## 2. 新建主导航侧边栏组件

- [ ] 2.1 新建 `frontend/src/components/layout/app-sidebar.tsx`：容器宽 240、满高、白底 `#FFFFFF`，纵向 flex，各区块水平内边距 16（内容宽 208 = 240 − 16×2），底部用户区 `mt-auto` 贴底。验证：组件渲染后容器宽度为 240 且四个区块自上而下排列。
- [ ] 2.2 品牌区：Logo 标记 28×28、圆角 8、主色 `#2C6ECB`；右侧产品名「Tripilot」Inter Bold 18、同主色，与标记水平间距 12；区块距顶部 24（对应画布 y=23）。验证：品牌区呈现标记与文字且均为主色。
- [ ] 2.3 「＋ 新建行程」按钮：208×40、圆角 10、主色 `#2C6ECB` 填充；文字「＋ 新建行程」Noto Sans SC Medium 14、白色；链接指向 `/`（沿用 `/trips/new` 现有的重定向语义，不新建路由）；距品牌区 20（对应画布 y=72）。验证：按钮尺寸为 208×40 且 `closest('a')` 的 href 为 `/`。
- [ ] 2.4 导航区两项「规划中」「我的行程」：每项 208×38、圆角 8、文字 Regular 14；选中项底色 `#E8F0FB` + 文字主色 `#2C6ECB`，未选中项无底色 + 文字 `#8A8F95`；两项间距 14（对应画布 y=140 / y=192）；「规划中」在上。验证：两项按序呈现，选中项与未选中项底色、文字色均不同。
- [ ] 2.5 选中态判定：以 `usePathname()` + `useSearchParams()` 推导——处于 `/trips` 且 `filter=PLANNING` 时「规划中」选中，处于 `/trips` 且为其他筛选时「我的行程」选中，不在 `/trips` 时两项均未选中。不照抄画布（画布 13 份复制的选中态固定高亮第一项，属复制时未逐页调整）。验证：在 `/trips`、`/trips?filter=PLANNING`、`/` 三处分别核对高亮项。
- [ ] 2.6 底部用户区：头像 36×36、圆角 18、底色 `#E8F0FB`，内含用户名首字（Bold 14、主色）；用户名 Regular 14、`#1B1E21`，`display_name` 缺失时回退邮箱；设置图标 28×28 置于行右侧（对应画布 x=200 y=840）。验证：用户名为空时展示邮箱，头像呈现首字。
- [ ] 2.7 设置图标点击行为以空函数预留（`onClick={() => {}}`），**不得**使用 `disabled`——禁用态会让图标变灰、无法点击，与「呈现设置图标」的要求冲突。验证：点击后无导航、无可见变化，且图标不是禁用样式。
- [ ] 2.8 删除 `frontend/src/components/layout/conversation-sidebar.tsx`（会话列表形态整体替换，不留兼容分支）。验证：全项目无该文件的引用残留。

## 3. 外壳接入与嵌套清理

- [ ] 3.1 `frontend/src/components/layout/app-shell.tsx` 默认侧边栏槽由 `ConversationSidebar` 改为 `AppSidebar`，并在 `{sidebar}` 外补 `<Suspense fallback={null}>`（侧边栏 2.5 用到 `useSearchParams`）。验证：已登录任意页面只呈现一个主导航侧边栏。
- [ ] 3.2 移除 `frontend/src/app/trips/layout.tsx` 内嵌套的那层 `<AppShell sidebar={null}>`——根布局已包 AppShell，该层只是空壳，从未真正去掉侧边栏。保留该文件的容器职责（`max-w-[1200px] px-8`）。验证：访问 `/trips` 不出现重复侧边栏或额外缩进，内容区宽度仍为 1200。
- [ ] 3.3 确认 `/trips` 内容区在 240 侧边栏存在时仍为 1200（1440 − 240 = 1200，与画布栅格一致），两列卡片网格不被压缩。验证：浏览器窗口 1440 宽下卡片仍为两列、列间距 32。

## 4. 清理会话列表数据源

- [ ] 4.1 移除 `frontend/src/lib/conversations-context.tsx`：其唯一消费方是已删除的会话列表，`conversation-input.tsx` 只剩 `refresh` 调用且刷新后无消费者，保留即死代码。同步移除根 `app/layout.tsx` 的 `ConversationsProvider` 包裹与 `conversation-input.tsx` 的 `useConversations` 引用。验证：项目内无 `useConversations` / `ConversationsProvider` 引用。
- [ ] 4.2 删除 `frontend/src/__tests__/lib/conversations-context.test.tsx`，并移除 `app-shell.test.tsx`、`conversation-input.test.tsx` 中对 `@/lib/conversations-context` 的 mock。验证：`npx vitest run` 无因缺失模块而失败的用例。

## 5. 测试

- [ ] 5.1 重写 `frontend/src/__tests__/components/app-shell.test.tsx`：四条旧断言全部围绕会话列表（「+ 新会话」「还没有会话」、会话标题链接、骨架屏），改为覆盖「未登录不呈现侧边栏」「已登录呈现主导航侧边栏」「仅呈现一个侧边栏」。验证：该用例文件通过。
- [ ] 5.2 新增 `frontend/src/__tests__/components/app-sidebar.test.tsx`：覆盖品牌区、新建按钮 href 为 `/`、两项导航与选中态（构造 `/trips` 与 `/trips?filter=PLANNING` 两种路径）、用户名缺失回退邮箱、点击设置图标无可见变化、不呈现会话列表项。验证：新用例文件通过。

## 6. 验证与收尾

- [ ] 6.1 运行 `npx tsc --noEmit`（约 4–5 分钟），确认无类型错误。
- [ ] 6.2 运行 `npm run lint`，确认无新增告警。
- [ ] 6.3 浏览器手工冒烟：已登录后全站左侧出现主导航侧边栏；点「规划中」进入 `/trips?filter=PLANNING` 且页内标签同步为「规划中」；点「我的行程」回到全量；直接粘贴带筛选参数的地址可复现；点「＋ 新建行程」进入新对话页；点设置图标无任何反应。
- [ ] 6.4 `openspec validate app-sidebar-ui` 通过后归档；**归档后立即检查** `openspec/specs/conversation-list-ui/spec.md` 的 Purpose 是否被 archive 重置——该文件 Purpose 已手工改写（声明不承载会话列表），若被重置需重新编辑一次。
