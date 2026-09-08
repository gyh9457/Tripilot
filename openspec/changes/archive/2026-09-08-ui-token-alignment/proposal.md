## Why

前端页面一致性审计（`docs/page-consistency-audit.md`）暴露了根因级问题：Ardot 设计令牌从未映射到代码主题层。`globals.css` 的 `:root` 仍是 shadcn 默认 oklch 令牌，导致全站并存「shadcn 默认色系」与「组件内联 Ardot hex」两套体系；设计指定的 Noto Sans SC + Inter 字体从未被 `next/font` 加载；圆角尺度混乱；只读会话视图缺失行程时间线。这些问题同源——视觉系统无单一真相源，现在一并收口，避免逐页打补丁。

## What Changes

- **P0 · 主题映射（架构根因）**：在 `globals.css` / Tailwind 主题层建立单一 Ardot 设计令牌主题，替换 shadcn 默认令牌，使 shadcn 原语 variant 与组件内联色统一到同一套，自动消除 auth / 会话页的错误默认色与用户气泡色偏差。
- **P1 · 明确偏差**：修正散落色值 typo（`#2B6EBB` → 主色蓝）、统一文本主色（当前代码全用其一）、以画布为准核对令牌真伪；真正加载设计指定字体（Noto Sans SC + Inter），使 `font-['Noto_Sans_SC']` / `font-['Inter']` 生效。
- **P2 · 规范统一**：圆角收敛为统一档位（替换散落的 `8/10/12/13/16/2xl px`），间距与标题字号对齐设计（纵向内边距、登录页 `text-2xl` 标题）。
- **P3 · 覆盖度缺口**：只读会话视图渲染行程时间线（G1）；加载态统一（spinner 与 Skeleton 择一，G2）；行程列表卡片提供删除入口（G5）；补「微调闭环」显式入口（页 6）；清理闲置令牌（`#39404A` 等）。

## Capabilities

### New Capabilities

- `app-visual-system`：前端统一设计令牌系统——单一真相源覆盖颜色、字体、圆角、间距、加载态，并保证跨页面视觉一致；任何页面不得再出现与令牌体系冲突的内联硬编码色值。

### Modified Capabilities

- `conversation-session`：只读会话视图应当渲染行程时间线（G1），并提供进入「微调闭环」的显式入口（页 6）。
- `trips-list-ui`：行程卡片应当提供删除入口（G5）。

## Impact

- 受影响代码：`frontend/src/app/globals.css`、Tailwind 主题配置、各页面与组件 className（`login-form`、`register-form`、`app-sidebar`、`trip-list`、`trip-card`、`conversation-detail`、`settings-*` 等）。
- 字体依赖：以 `next/font/google` 引入 Noto Sans SC 与 Inter 并绑定变量；现有 Geist 保留作系统回退或按需替换，具体取舍在 design 阶段定。
- 画布现状：目标 Ardot 文件（`fileId 721827801420385`）未定义本地变量集合，也无本地共享样式（`export_variables` 返回空 `:root`，`fetch_variables` / `fetch_styles` 均为空）。因此 P0 无法走「从画布同步变量」，而须在代码层以既有文档化令牌集为工作真值手动建立主题映射；少数令牌真伪（`#1A1E21` vs `#1B1E21`、`#1B4F8C` 渐变深蓝、圆角档位）在 design 阶段以画布节点级核对或沿用既有转录值。
- 已知缺口（本次不覆盖）：页 12「加载失败」为非画布居中设计的部分态、功能完整，本次不修；G3「需求澄清对话式总结确认」经核对已在 `conversational-input` 以「输出自然语言总结供确认」覆盖、仅缺独立气泡样式，本次 defer 作已知缺口，后续单独评估。
