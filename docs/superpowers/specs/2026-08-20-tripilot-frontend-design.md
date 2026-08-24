# Tripilot 前端设计文档

> 2026-08-20 | Next.js 前端——AI 旅行行程规划助手

## 1. 概述

Tripilot 后端 MVP 已完成（FastAPI + DDD + PostgreSQL + JWT + AI 行程生成），对外暴露 REST JSON API。本文档定义前端的技术方案，目标是实现完整的前端 MVP，覆盖注册/登录、行程 CRUD 全流程。

### 关键决策

| 维度 | 决策 |
|------|------|
| 框架 | Next.js 15+ (App Router) |
| 语言 | TypeScript |
| 样式 | Tailwind CSS |
| 组件库 | shadcn/ui (Radix UI) |
| 部署方式 | 同仓库 `frontend/` 目录，前后端分离 |
| 跨域 | 后端 CORSMiddleware |
| 认证 | httpOnly Cookie（后端 Set-Cookie） |
| 数据请求 | Server Components: fetch；Client Components: fetch + useState |
| 视觉风格 | 简洁工具风（Notion/Linear） |
| 设备 | 桌面优先 |
| 范围 | 完整 MVP（注册/登录 + 行程 CRUD） |

---

## 2. 架构设计

### 2.1 整体架构

```
┌─────────────────────┐     ┌─────────────────────┐
│   Next.js 前端       │     │   FastAPI 后端       │
│   localhost:3000     │────▶│   localhost:8000     │
│                     │JSON │                     │
│  App Router         │◀────│  /api/v1/*           │
│  Server Components  │     │  CORS + Cookie Auth  │
│  Client Components  │     │                     │
└─────────────────────┘     └─────────────────────┘
```

### 2.2 目录结构

```
frontend/
├── next.config.ts
├── tailwind.config.ts
├── tsconfig.json
├── package.json
├── components.json              # shadcn/ui 配置
├── src/
│   ├── app/
│   │   ├── layout.tsx           # 根布局：AuthProvider + Toaster
│   │   ├── page.tsx             # 重定向：已登录→/trips，未登录→/login
│   │   ├── login/page.tsx       # 登录页
│   │   ├── register/page.tsx    # 注册页
│   │   └── trips/
│   │       ├── layout.tsx       # 受保护布局（AuthGuard + Header）
│   │       ├── page.tsx         # 行程列表（Server Component）
│   │       ├── new/page.tsx     # 创建行程（Client Component）
│   │       └── [id]/
│   │           ├── page.tsx     # 行程详情（Server Component）
│   │           └── edit/
│   │               └── page.tsx # 编辑行程（Client Component）
│   ├── components/
│   │   ├── ui/                  # shadcn/ui 组件
│   │   ├── auth/
│   │   │   ├── login-form.tsx
│   │   │   └── register-form.tsx
│   │   ├── trips/
│   │   │   ├── trip-card.tsx        # 列表卡片
│   │   │   ├── trip-form.tsx        # 创建表单
│   │   │   ├── day-timeline.tsx     # 日时间线
│   │   │   ├── trip-item-card.tsx   # 活动卡片
│   │   │   └── status-badge.tsx     # 状态标签
│   │   └── layout/
│   │       ├── header.tsx           # 顶部导航
│   │       └── auth-guard.tsx       # 登录保护
│   ├── lib/
│   │   ├── api.ts               # API 客户端
│   │   ├── auth-context.tsx      # 认证状态管理
│   │   └── utils.ts             # 日期格式化等工具
│   ├── types/
│   │   └── index.ts             # API 类型定义
│   └── __tests__/               # 前端测试
```

### 2.3 分层逻辑

- `app/` 只放路由页面，不做业务逻辑
- `components/` 按功能域分组（auth / trips / layout），每个组件只做一件事
- `lib/` 放跨组件共享的逻辑（API client、auth context）
- `types/` 放 API 契约对应的 TypeScript 类型

### 2.4 Server / Client Component 边界

| 能力 | Server Component | Client Component |
|------|:--:|:--:|
| 数据获取（fetch） | ✅ | ❌（用 lib/api.ts） |
| hooks（useState, useEffect） | ❌ | ✅ |
| 事件处理（onClick, onSubmit） | ❌ | ✅ |
| shadcn/ui 交互组件 | ❌ | ✅ |
| 首屏渲染 | ✅ 服务端直出 HTML | ❌ JS 激活 |

**规则**：
- 列表页、详情页用 Server Component 获取数据，传给子组件 props
- 表单、按钮等交互组件用 `'use client'`
- 所有组件通过 props 接收数据，不自己发请求

---

## 3. 认证设计

### 3.1 认证流程

```
登录/注册
  → POST /auth/login（credentials: 'include'）
  → 后端 Set-Cookie: access_token, refresh_token
  → AuthContext 更新 user 状态
  → router.push('/trips')

API 请求
  → fetch(url, { credentials: 'include' }) 浏览器自动带 cookie
  → 401 → POST /auth/refresh
     → 成功：cookie 更新，重试请求
     → 失败：AuthContext 清空 → router.push('/login')

路由保护
  → AuthGuard 组件检查 AuthContext.user
  → user 为 null → redirect('/login')
  → user 存在 → 渲染 children
```

### 3.2 Token 存储

- access_token 和 refresh_token 存 httpOnly cookie（JS 不可读）
- access_token path=/api，max_age=900s
- refresh_token path=/api/v1/auth，max_age=604800s
- 前端 `fetch` 加 `credentials: 'include'`，cookie 自动随请求发送

### 3.3 AuthContext

```typescript
type AuthState = {
  user: { id: string; email: string; display_name: string } | null;
  isLoading: boolean;
  login: (email: string, password: string) => Promise<void>;
  register: (email: string, password: string, display_name?: string) => Promise<void>;
  logout: () => Promise<void>;
};
```

- `'use client'` Provider，包裹根布局
- 初始化时调 `/auth/refresh` 验证登录态
- login/register 成功后从响应中获取 user 信息
- logout 调 `/auth/logout` 清除 cookie + 清空 user

---

## 4. 页面设计

### 4.1 登录/注册页

- 居中卡片布局，Logo + 标题
- 邮箱 + 密码 + 提交按钮
- 注册页多一个显示名称字段
- 底部链接切换登录/注册
- 错误提示在字段下方

### 4.2 行程列表页（Dashboard）

- 顶部 Header（Logo + 用户菜单）
- 卡片网格展示行程：城市、国家、日期、天数、状态标签、兴趣标签
- 空状态：引导创建第一个行程
- "创建行程"按钮
- 点击卡片进入详情页
- **Server Component**：直接 fetch API 渲染

### 4.3 创建行程页

- 目的地输入：城市（必填）、国家（必填）、区域（选填）
- 日期选择：开始日期、结束日期
- 偏好设置：兴趣（多选 Chip）、预算、节奏、住宿
- 提交后 Loading 状态（AI 生成中）
- 成功后跳转详情页
- **Client Component**：表单交互

### 4.4 行程详情页

- 行程概览（目的地、日期、偏好标签、状态）
- 操作按钮：编辑、删除（确认对话框）
- 垂直时间线：每天一个段落，活动卡片按时间排列
- 活动卡片：类型图标、名称、描述、位置、时间段
- **Server Component**：直接 fetch API 渲染

### 4.5 编辑行程页

- 状态下拉选择（draft → confirmed，主要用例）
- 天数以只读形式展示（MVP 范围；后续可增强结构化编辑）
- 保存后返回详情
- **Client Component**：表单交互

---

## 5. 组件树与数据流

### 5.1 组件依赖

```
RootLayout
├── AuthProvider ('use client')
│   ├── Toaster
│   └── Page
│
├── /login, /register
│   └── LoginForm / RegisterForm ('use client')
│
└── /trips (AuthGuard 包裹)
    ├── Header ('use client')
    ├── TripList (Server Component)
    │   └── TripCard[] (Server Component)
    │       └── StatusBadge
    ├── TripForm ('use client')         ← /new
    ├── TripDetail (Server Component)   ← /[id]
    │   └── DayTimeline
    │       └── TripItemCard[]
    └── TripEditor ('use client')       ← /[id]/edit
```

### 5.2 数据流

```
Server Components (列表、详情):
  Page → fetch(API_URL + path, {credentials: 'include'})
       → 数据传给子组件 props
       → 渲染 HTML

Client Components (表单、交互):
  Component → api.trips.create(data)
            → 成功 → toast + router.push()
            → 失败 → setError 显示错误

Auth State:
  AuthProvider → /auth/refresh → 设 user 状态
  所有 Client Component → useAuth() 读取 user
  Server Component → 由 AuthGuard 保护，不依赖 auth state
```

### 5.3 API Client (`lib/api.ts`)

```typescript
const API_BASE = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000/api/v1';

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    ...options,
    credentials: 'include',
    headers: {
      'Content-Type': 'application/json',
      ...options?.headers,
    },
  });

  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new ApiError(body.message || '请求失败', res.status, body.error);
  }

  if (res.status === 204) return undefined as T;
  return res.json();
}
```

**关键点**：
- 不管理 token（cookie 由浏览器自动处理）
- 不处理 401 重试（httpOnly cookie 下，由后端或中间件处理）
- `credentials: 'include'` 确保 cookie 随请求发送
- `ApiError` 类包含 `message`、`status`、`code`

---

## 6. 错误处理

### 6.1 分层策略

| 层 | 职责 |
|----|------|
| UI 层 | Toast 通知（网络/服务器错误）、表单内联错误、空状态/404 |
| API Client 层 | ApiError 封装 {message, status, code} |
| 后端 | DomainError → `{"error": code, "message": ...}` |

### 6.2 错误类型与处理

| 场景 | 展示方式 |
|------|---------|
| 邮箱格式错误 / 密码太短 | 字段下方红色文字 |
| 邮箱已注册 (409) | 表单顶部 alert |
| 密码错误 (401) | 表单顶部 "邮箱或密码错误" |
| 未登录访问受保护页 | 重定向 /login |
| 行程不存在 (404) | 专门 404 页面 |
| 日期范围非法 (400) | 日期字段下方 |
| 网络错误 | Toast "网络连接失败，请重试" |
| 服务器错误 (500) | Toast "服务器错误，请稍后重试" |

### 6.3 空状态

- 行程列表为空 → "还没有行程，创建第一个"
- 行程详情加载中 → Skeleton 骨架屏
- 天数为空 → "AI 正在生成行程..."

---

## 7. 后端改动

### 7.1 CORS 中间件

`backend/src/presentation/app.py`：添加 `CORSMiddleware`，从环境变量读取 origins。

### 7.2 认证路由改为 Set-Cookie

`backend/src/presentation/routes/auth.py`：login/register/refresh 响应设置 httpOnly cookie，不再返回 token 在 body 中。

### 7.3 新增 logout 路由

`POST /api/v1/auth/logout`：清除 access_token 和 refresh_token cookie。

### 7.4 认证中间件读 cookie

`backend/src/presentation/dependencies.py`：`get_current_user` 从 `request.cookies` 读取 token。

### 7.5 改动文件清单

| 文件 | 改动 |
|------|------|
| `backend/src/presentation/app.py` | 添加 CORSMiddleware |
| `backend/src/presentation/routes/auth.py` | 改为 Set-Cookie，新增 logout |
| `backend/src/presentation/dependencies.py` | `get_current_user` 从 cookie 读 token |
| `backend/src/presentation/schemas/auth.py` | 响应体改为只返回 user |
| `backend/.env` / `.env.example` | 添加 `CORS_ORIGINS` |
| `backend/tests/e2e/` | 更新测试适配 cookie 认证 |

---

## 8. 前端测试策略

### 8.1 测试分层

| 层 | 工具 | 覆盖目标 |
|----|------|---------|
| 类型检查 | TypeScript | API 类型与后端契约一致 |
| 单元测试 | Vitest + Testing Library | 关键组件、API client |

### 8.2 测试范围

- `LoginForm` / `RegisterForm`：表单验证逻辑
- `TripCard`：不同状态渲染
- `StatusBadge`：状态→颜色映射
- `DayTimeline`：多天数据渲染
- `api.ts`：请求构建、错误处理

### 8.3 不需要测的

- shadcn/ui 组件（第三方库）
- Server Components（类型检查已覆盖）
- 完整 E2E 流程（后端已有 E2E 测试）

---

## 9. 路由设计

| 路由 | 权限 | 组件类型 | 说明 |
|------|------|---------|------|
| `/login` | 公开 | Client | 登录表单 |
| `/register` | 公开 | Client | 注册表单 |
| `/trips` | 需登录 | Server | 行程卡片列表 |
| `/trips/new` | 需登录 | Client | 创建行程表单 |
| `/trips/[id]` | 需登录 | Server | 行程详情（时间线） |
| `/trips/[id]/edit` | 需登录 | Client | 编辑行程 |

---

## 10. shadcn/ui 组件清单

Button, Input, Card, Label, Select, Badge, Calendar, Textarea, Dialog, Toast, Skeleton, DropdownMenu, Popover

---

## 11. 环境变量

### 前端 (`frontend/.env.local`)

```
NEXT_PUBLIC_API_URL=http://localhost:8000/api/v1
```

### 后端 (`backend/.env` 新增)

```
CORS_ORIGINS=http://localhost:3000
```