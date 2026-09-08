# Tasks

实现严格以 Ardot 画布为单一事实源：**「13. 设置菜单」**（菜单 popover）、**「8. 系统设置展开」**（系统设置弹窗）。尺寸、圆角、色值均按对应画布页忠实还原，任务中不重复列值；唯一需显式决策的色值为退出登录红（见任务 2）。复用 `components/ui` 的 `dialog.tsx` 与 `dropdown-menu.tsx`（shadcn 原语），不手搓浮层。

## 1. 设置图标改为菜单触发（app-sidebar.tsx）

- 将底部用户区设置图标的 `<button onClick={() => {}}>` 改为 `DropdownMenu` 的 `DropdownMenuTrigger`（收敛同一图标，保留 `aria-label="设置"` 与 lucide `Settings`）。
- 菜单锚定位置严格按画布「13. 设置菜单」：在设置图标右上方附近弹出（右边缘对齐图标），不引入新路由。

## 2. 新增 settings-menu 下拉组件

- 新建 `frontend/src/components/layout/settings-menu.tsx`（或在 `app-sidebar.tsx` 内联，保持单一组件可读）。
- 复用 `components/ui/dropdown-menu.tsx`：`DropdownMenu` + `DropdownMenuTrigger`（即设置图标）+ `DropdownMenuContent` + `DropdownMenuItem` × 2。
- 两项内容与行为：
  - 「系统设置」：左 16×16 图标（lucide `Settings`），点击 → 打开系统设置弹窗（见任务 3）。
  - 「退出登录」：左 16×16 图标（lucide `LogOut`），**文字红 `#E5484D`（画布忠实还原，区别于项目令牌板错误红 `#D64545`）**，点击 → 调用 `useAuth().logout()`，跳转登录页，**不做二次确认**。
- 菜单卡片视觉（白底、边框、圆角、两项高度与分隔线、文字色）严格按画布「13. 设置菜单」还原。

## 3. 新增 settings-dialog 系统设置弹窗

- 新建 `frontend/src/components/layout/settings-dialog.tsx`。
- 复用 `components/ui/dialog.tsx`：`Dialog` + `DialogContent` + `DialogHeader`（标题「系统设置」）+ 关闭「×」(`DialogClose`) + `DialogFooter`（取消 / 确定）。
- 弹窗视觉（遮罩透明度、卡片尺寸与圆角与边框、标题字重与色、占位内容区底与文案色、按钮尺寸与主色）严格按画布「8. 系统设置展开」还原；占位内容区文案为「设置项待定（后续补充）」。
- 行为：取消 / 点击遮罩 / 点击「×」/ 点击「确定」均关闭弹窗；「确定」为占位，点击仅关闭、不持久化任何设置。

## 4. 接线与状态

- `settings-menu` 持有「系统设置弹窗是否打开」状态（`useState`）；点击「系统设置」打开，`settings-dialog` 的 `onOpenChange(false)` 关闭。
- 注意：从 `DropdownMenu` 打开 `Dialog` 时，`DropdownMenu` 应先关闭（避免两层浮层焦点/层级冲突）；`Dialog` 与侧边栏同处已登录上下文，无需额外鉴权。
- 退出登录直接调用 `logout()`，跳转登录页由 `auth-context` 负责。

## 5. 测试

- `app-sidebar.test.tsx`：设置图标点击后渲染含「系统设置」「退出登录」的菜单（查询 DOM 文本）。
- 新增 `settings-menu.test.tsx` / `settings-dialog.test.tsx`：验证①菜单项渲染且点击「系统设置」打开弹窗；②点击「退出登录」调用 `useAuth().logout`（`logout` 做 spy）且无需确认弹窗；③弹窗四路关闭（取消 / 遮罩 / × / 确定）；④「确定」不持久化。
- 退出登录与弹窗开关以 DOM 查询 + spy 验证，避免依赖真实路由跳转。

## 6. 校验

- `openspec validate settings-menu` 通过。
- `npx tsc --noEmit` 无类型错误。
- `eslint` 改动文件无新增问题（既有 problem 不在范围）。
- 测试在本地真终端 `npx vitest run` 验证（本沙箱 jsdom 导入超时无法跑，见环境限制）。
- 浏览器手工冒烟：菜单定位、弹窗四路关闭、退出登录跳转登录页。
