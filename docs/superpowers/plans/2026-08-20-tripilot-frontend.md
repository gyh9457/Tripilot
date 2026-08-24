# Tripilot 前端实现计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 为 Tripilot 构建 Next.js 前端，实现注册/登录 + 行程 CRUD 全流程，httpOnly Cookie 认证，前后端分离部署。

**Architecture:** Next.js 15+ App Router，Server Components 负责数据获取，Client Components 负责交互，原生 fetch + useState 管理状态，shadcn/ui 组件库，Tailwind CSS 样式。

**Tech Stack:** Next.js 15, TypeScript, Tailwind CSS, shadcn/ui (Radix UI), Vitest, Testing Library

**Spec:** `docs/superpowers/specs/2026-08-20-tripilot-frontend-design.md`

## Global Constraints

- 桌面优先设计
- 简洁工具风（Notion/Linear 风格）
- httpOnly Cookie 认证（非 localStorage）
- 原生 fetch + useState（不引入 TanStack Query）
- 单页创建表单
- 垂直时间线展示行程
- 编辑页 MVP 只支持状态修改，天数只读

---

### Task 1: 后端 CORS 中间件

**Files:**
- Modify: `backend/src/presentation/app.py`
- Modify: `backend/.env`
- Modify: `backend/.env.example`

**Interfaces:**
- Produces: CORS 中间件已配置，允许前端跨域请求

- [ ] **Step 1: 添加 CORS 中间件到 create_app()**

```python
# backend/src/presentation/app.py
import os
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from src.presentation.error_handlers import register_exception_handlers
from src.presentation.routes import auth, health, trips


def create_app() -> FastAPI:
    app = FastAPI(title="Tripilot API", version="0.1.0")

    # CORS 配置
    origins = os.getenv("CORS_ORIGINS", "http://localhost:3000").split(",")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    register_exception_handlers(app)
    app.include_router(health.router, prefix="/api/v1")
    app.include_router(auth.router, prefix="/api/v1")
    app.include_router(trips.router, prefix="/api/v1")
    return app


app = create_app()
```

- [ ] **Step 2: 添加环境变量**

```bash
# backend/.env 追加
CORS_ORIGINS=http://localhost:3000

# backend/.env.example 追加
CORS_ORIGINS=http://localhost:3000
```

- [ ] **Step 3: 验证后端启动正常**

Run: `cd backend && uv run uvicorn src.main:app --reload`
Expected: 服务启动，无报错

- [ ] **Step 4: Commit**

```bash
git add backend/src/presentation/app.py backend/.env backend/.env.example
git commit -m "feat: add CORS middleware for frontend"
```

---

### Task 2: 后端认证路由改为 Set-Cookie

**Files:**
- Modify: `backend/src/presentation/routes/auth.py`
- Modify: `backend/src/presentation/schemas/auth.py`

**Interfaces:**
- Consumes: `AuthUseCases.login/register/refresh` (existing)
- Produces: login/register/refresh 响应设置 httpOnly cookie，返回 user 信息而非 token

- [ ] **Step 1: 更新 auth schemas**

```python
# backend/src/presentation/schemas/auth.py
from pydantic import BaseModel, EmailStr, Field


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8)
    display_name: str | None = None


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class UserResponse(BaseModel):
    id: str
    email: str
    display_name: str | None = None
```

- [ ] **Step 2: 更新 auth routes 设置 cookie**

```python
# backend/src/presentation/routes/auth.py
from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from src.application.use_cases.auth_use_cases import AuthUseCases
from src.domain.exceptions import InvalidCredentialsError
from src.presentation.dependencies import get_auth_use_cases
from src.presentation.schemas.auth import (
    LoginRequest,
    RegisterRequest,
    UserResponse,
)

router = APIRouter(prefix="/auth", tags=["auth"])


def _set_auth_cookies(response: JSONResponse, access_token: str, refresh_token: str):
    response.set_cookie(
        key="access_token",
        value=access_token,
        httponly=True,
        secure=False,
        samesite="lax",
        max_age=900,
        path="/api",
    )
    response.set_cookie(
        key="refresh_token",
        value=refresh_token,
        httponly=True,
        secure=False,
        samesite="lax",
        max_age=604800,
        path="/api/v1/auth",
    )


@router.post("/register", status_code=201)
async def register(
    body: RegisterRequest,
    auth: AuthUseCases = Depends(get_auth_use_cases),
):
    user = await auth.register(body.email, body.password, body.display_name)
    access, refresh = await auth.login(body.email, body.password)
    response = JSONResponse(
        content=UserResponse(
            id=str(user.id), email=user.email, display_name=user.display_name
        ).model_dump(),
        status_code=201,
    )
    _set_auth_cookies(response, access, refresh)
    return response


@router.post("/login")
async def login(
    body: LoginRequest,
    auth: AuthUseCases = Depends(get_auth_use_cases),
):
    access, refresh = await auth.login(body.email, body.password)
    user = await auth.get_user_from_token(access)
    response = JSONResponse(
        content=UserResponse(
            id=str(user.id), email=user.email, display_name=user.display_name
        ).model_dump()
    )
    _set_auth_cookies(response, access, refresh)
    return response


@router.post("/refresh")
async def refresh(
    request: Request,
    auth: AuthUseCases = Depends(get_auth_use_cases),
):
    refresh_token = request.cookies.get("refresh_token")
    if not refresh_token:
        raise InvalidCredentialsError("missing refresh token")
    access = await auth.refresh(refresh_token)
    user = await auth.get_user_from_token(access)
    response = JSONResponse(
        content=UserResponse(
            id=str(user.id), email=user.email, display_name=user.display_name
        ).model_dump()
    )
    response.set_cookie(
        key="access_token",
        value=access,
        httponly=True,
        secure=False,
        samesite="lax",
        max_age=900,
        path="/api",
    )
    return response


@router.post("/logout")
async def logout():
    response = JSONResponse(content={"message": "logged out"})
    response.delete_cookie("access_token", path="/api")
    response.delete_cookie("refresh_token", path="/api/v1/auth")
    return response
```

- [ ] **Step 3: 验证后端启动正常**

Run: `cd backend && uv run uvicorn src.main:app --reload`
Expected: 服务启动，无 import 错误

- [ ] **Step 4: Commit**

```bash
git add backend/src/presentation/routes/auth.py backend/src/presentation/schemas/auth.py
git commit -m "feat: switch auth to httpOnly cookie-based flow"
```

---

### Task 3: 后端依赖改为从 cookie 读 token

**Files:**
- Modify: `backend/src/presentation/dependencies.py`

**Interfaces:**
- Consumes: `AuthUseCases.get_user_from_token` (existing)
- Produces: `get_current_user` 从 `request.cookies` 读 token

- [ ] **Step 1: 更新 get_current_user 从 cookie 读 token**

```python
# backend/src/presentation/dependencies.py — 替换 get_current_user 函数
from fastapi import Request

# ... 保留所有其他 import 和依赖函数 ...

async def get_current_user(
    request: Request,
    auth: AuthUseCases = Depends(get_auth_use_cases),
) -> User:
    token = request.cookies.get("access_token")
    if not token:
        raise InvalidCredentialsError("未登录")
    return await auth.get_user_from_token(token)
```

删除原有的 `_bearer` 和 `HTTPBearer` 相关代码。

- [ ] **Step 2: 验证后端启动正常**

Run: `cd backend && uv run uvicorn src.main:app --reload`
Expected: 服务启动，无 import 错误

- [ ] **Step 3: Commit**

```bash
git add backend/src/presentation/dependencies.py
git commit -m "feat: read auth token from httpOnly cookie"
```

---

### Task 4: 更新后端 E2E 测试适配 cookie 认证

**Files:**
- Modify: `backend/tests/e2e/test_auth_routes.py`
- Modify: `backend/tests/e2e/test_trip_routes.py`
- Modify: `backend/tests/e2e/test_full_flow.py`

**Interfaces:**
- Consumes: cookie-based auth API (Task 2, 3)
- Produces: 所有 E2E 测试通过

- [ ] **Step 1: 更新 test_auth_routes.py 适配 cookie 响应**

```python
# backend/tests/e2e/test_auth_routes.py
# 修改 test_register_and_login_flow — 验证 cookie 设置
async def test_register_and_login_flow(client):
    resp = await client.post(
        "/api/v1/auth/register",
        json={"email": "alice@example.com", "password": "password123", "display_name": "Alice"},
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["email"] == "alice@example.com"
    assert data["display_name"] == "Alice"
    # 验证 cookie 被设置
    assert "access_token" in resp.cookies
    assert "refresh_token" in resp.cookies

    resp = await client.post(
        "/api/v1/auth/login",
        json={"email": "alice@example.com", "password": "password123"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["email"] == "alice@example.com"
    assert "access_token" in resp.cookies


# 修改 test_refresh_returns_new_access — refresh 从 cookie 读 token，无需 body
async def test_refresh_returns_new_access(client):
    await client.post(
        "/api/v1/auth/register",
        json={"email": "dave@example.com", "password": "password123"},
    )
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": "dave@example.com", "password": "password123"},
    )
    # 使用 login 设置的 cookie 调 refresh
    resp = await client.post(
        "/api/v1/auth/refresh",
        cookies={"refresh_token": login.cookies["refresh_token"]},
    )
    assert resp.status_code == 200
    assert resp.json()["email"] == "dave@example.com"
```

- [ ] **Step 2: 更新 test_trip_routes.py _register_and_token 适配 cookie**

```python
# backend/tests/e2e/test_trip_routes.py
# 修改 _register_and_token 函数 — 返回 cookies 而非 token string
async def _register_and_cookies(client) -> dict:
    email = f"user-{uuid4().hex[:8]}@example.com"
    await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "password123"},
    )
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "password123"},
    )
    return {"access_token": login.cookies["access_token"]}

# 所有测试中的 headers = {"Authorization": f"Bearer {token}"} 改为 cookies=cookies
```

- [ ] **Step 3: 更新 test_full_flow.py 适配 cookie**

```python
# backend/tests/e2e/test_full_flow.py
# 修改完整流程 — 使用 cookies 认证
async def test_full_user_journey(client):
    email = f"traveller-{uuid4().hex[:8]}@example.com"
    password = "password123"

    # 注册
    reg = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": password},
    )
    assert reg.status_code == 201
    cookies = {"access_token": reg.cookies["access_token"]}

    # 创建行程
    created = await client.post(
        "/api/v1/trips",
        json={
            "destination": {"city": "东京", "country": "日本"},
            "date_range": {"start_date": "2026-09-01", "end_date": "2026-09-05"},
            "preferences": {"interests": ["美食", "历史"], "budget_level": "high"},
        },
        cookies=cookies,
    )
    assert created.status_code == 201
    # ... 其余断言保持不变
```

- [ ] **Step 4: 运行 E2E 测试验证**

Run: `cd backend && uv run pytest tests/e2e/ -v`
Expected: 全部 PASS

- [ ] **Step 5: Commit**

```bash
git add backend/tests/e2e/
git commit -m "test: update e2e tests for cookie-based auth"
```

---

### Task 5: 前端脚手架 Next.js 项目

**Files:**
- Create: `frontend/` (整个项目目录)

**Interfaces:**
- Produces: 可运行的 Next.js 项目骨架

- [ ] **Step 1: 创建 Next.js 项目**

```bash
cd /path/to/Tripilot
npx create-next-app@latest frontend --typescript --tailwind --eslint --app --src-dir --no-turbopack
```

- [ ] **Step 2: 安装测试依赖**

```bash
cd frontend
npm install -D vitest @testing-library/react @testing-library/jest-dom @testing-library/user-event jsdom @vitejs/plugin-react
```

- [ ] **Step 3: 配置 vitest**

```typescript
// frontend/vitest.config.ts
import { defineConfig } from 'vitest/config';
import react from '@vitejs/plugin-react';
import path from 'path';

export default defineConfig({
  plugins: [react()],
  test: {
    environment: 'jsdom',
    setupFiles: ['./src/__tests__/setup.ts'],
    globals: true,
  },
  resolve: {
    alias: {
      '@': path.resolve(__dirname, './src'),
    },
  },
});
```

- [ ] **Step 4: 创建测试 setup 文件**

```typescript
// frontend/src/__tests__/setup.ts
import '@testing-library/jest-dom/vitest';
```

- [ ] **Step 5: 添加 .env.local**

```bash
# frontend/.env.local
NEXT_PUBLIC_API_URL=http://localhost:8000/api/v1
```

- [ ] **Step 6: 更新 package.json 添加 test 脚本**

```json
// package.json scripts 添加
"test": "vitest run",
"test:watch": "vitest"
```

- [ ] **Step 7: 验证项目可启动**

```bash
cd frontend && npm run dev
```
Expected: Next.js 启动在 localhost:3000，显示默认页面

- [ ] **Step 8: Commit**

```bash
git add frontend/
git commit -m "feat: scaffold Next.js frontend project"
```

---

### Task 6: shadcn/ui 初始化

**Files:**
- Create: `frontend/components.json`
- Create: `frontend/src/components/ui/*`
- Modify: `frontend/src/app/globals.css`

**Interfaces:**
- Produces: shadcn/ui 组件可用（Button, Input, Card, Label, Select, Badge, Textarea, Dialog, Toast, Skeleton, DropdownMenu, Calendar）

- [ ] **Step 1: 初始化 shadcn/ui**

```bash
cd frontend
npx shadcn@latest init -d
```

- [ ] **Step 2: 添加所需组件**

```bash
cd frontend
npx shadcn@latest add button input card label select badge textarea dialog toast skeleton dropdown-menu calendar
```

- [ ] **Step 3: 验证组件导入正常**

```bash
cd frontend && npm run build
```
Expected: 构建成功，无错误

- [ ] **Step 4: Commit**

```bash
git add frontend/components.json frontend/src/components/ui/ frontend/src/app/globals.css
git commit -m "feat: add shadcn/ui components"
```

---

### Task 7: TypeScript 类型定义

**Files:**
- Create: `frontend/src/types/index.ts`

**Interfaces:**
- Produces: `User`, `Trip`, `Day`, `TripItem`, `CreateTripRequest`, `UpdateTripRequest`, `ApiError` 等类型

- [ ] **Step 1: 创建类型文件**

```typescript
// frontend/src/types/index.ts
export interface User {
  id: string;
  email: string;
  display_name: string | null;
}

export interface Destination {
  city: string;
  country: string;
  region?: string | null;
}

export interface DateRange {
  start_date: string;
  end_date: string;
}

export interface Preferences {
  interests: string[];
  budget_level: string;
  pace: string;
  accommodation_type?: string | null;
}

export interface TripItem {
  id: string;
  type: string;
  name: string;
  description: string;
  location: Record<string, unknown> | null;
  start_time: string | null;
  end_time: string | null;
  order: number;
}

export interface Day {
  id: string;
  day_number: number;
  date: string | null;
  items: TripItem[];
}

export interface Trip {
  id: string;
  destination: Destination;
  date_range: DateRange;
  preferences: Preferences;
  status: string;
  days: Day[];
}

export interface CreateTripRequest {
  destination: Destination;
  date_range: DateRange;
  preferences: Preferences;
}

export interface UpdateTripRequest {
  status?: string;
  days?: Day[];
}

export class ApiError extends Error {
  status: number;
  code: string;

  constructor(message: string, status: number, code: string) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.code = code;
  }
}
```

- [ ] **Step 2: 验证 TypeScript 编译**

```bash
cd frontend && npx tsc --noEmit
```
Expected: 无类型错误

- [ ] **Step 3: Commit**

```bash
git add frontend/src/types/
git commit -m "feat: add TypeScript API types"
```

---

### Task 8: API 客户端

**Files:**
- Create: `frontend/src/lib/api.ts`

**Interfaces:**
- Consumes: types from Task 7
- Produces: `api` 对象（auth.register, auth.login, auth.logout, auth.refresh, trips.list, trips.get, trips.create, trips.update, trips.delete）

- [ ] **Step 1: 创建 API 客户端**

```typescript
// frontend/src/lib/api.ts
import { ApiError, CreateTripRequest, Trip, UpdateTripRequest, User } from '@/types';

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
    throw new ApiError(
      body.message || '请求失败',
      res.status,
      body.error || 'unknown',
    );
  }

  if (res.status === 204) return undefined as T;
  return res.json();
}

export const api = {
  auth: {
    register: (data: { email: string; password: string; display_name?: string }) =>
      request<User>('/auth/register', {
        method: 'POST',
        body: JSON.stringify(data),
      }),
    login: (data: { email: string; password: string }) =>
      request<User>('/auth/login', {
        method: 'POST',
        body: JSON.stringify(data),
      }),
    logout: () =>
      request<void>('/auth/logout', { method: 'POST' }),
    me: () =>
      request<User>('/auth/refresh', { method: 'POST' }),
  },
  trips: {
    list: () => request<Trip[]>('/trips'),
    get: (id: string) => request<Trip>(`/trips/${id}`),
    create: (data: CreateTripRequest) =>
      request<Trip>('/trips', {
        method: 'POST',
        body: JSON.stringify(data),
      }),
    update: (id: string, data: UpdateTripRequest) =>
      request<Trip>(`/trips/${id}`, {
        method: 'PATCH',
        body: JSON.stringify(data),
      }),
    delete: (id: string) =>
      request<void>(`/trips/${id}`, { method: 'DELETE' }),
  },
};
```

- [ ] **Step 2: 验证 TypeScript 编译**

```bash
cd frontend && npx tsc --noEmit
```
Expected: 无类型错误

- [ ] **Step 3: Commit**

```bash
git add frontend/src/lib/api.ts
git commit -m "feat: add API client with cookie-based auth"
```

---

### Task 9: AuthContext

**Files:**
- Create: `frontend/src/lib/auth-context.tsx`

**Interfaces:**
- Consumes: `api.auth` from Task 8
- Produces: `AuthProvider`, `useAuth` hook

- [ ] **Step 1: 创建 AuthContext**

```typescript
// frontend/src/lib/auth-context.tsx
'use client';

import { createContext, useCallback, useContext, useEffect, useState } from 'react';
import { api } from '@/lib/api';
import { User } from '@/types';

interface AuthState {
  user: User | null;
  isLoading: boolean;
  login: (email: string, password: string) => Promise<void>;
  register: (email: string, password: string, display_name?: string) => Promise<void>;
  logout: () => Promise<void>;
}

const AuthContext = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [isLoading, setIsLoading] = useState(true);

  useEffect(() => {
    api.auth.me()
      .then((userData) => setUser(userData))
      .catch(() => setUser(null))
      .finally(() => setIsLoading(false));
  }, []);

  const login = useCallback(async (email: string, password: string) => {
    const userData = await api.auth.login({ email, password });
    setUser(userData);
  }, []);

  const register = useCallback(async (email: string, password: string, display_name?: string) => {
    const userData = await api.auth.register({ email, password, display_name });
    setUser(userData);
  }, []);

  const logout = useCallback(async () => {
    await api.auth.logout();
    setUser(null);
  }, []);

  return (
    <AuthContext.Provider value={{ user, isLoading, login, register, logout }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth(): AuthState {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth must be used within AuthProvider');
  return ctx;
}
```

- [ ] **Step 2: 验证 TypeScript 编译**

```bash
cd frontend && npx tsc --noEmit
```
Expected: 无类型错误

- [ ] **Step 3: Commit**

```bash
git add frontend/src/lib/auth-context.tsx
git commit -m "feat: add AuthContext provider and useAuth hook"
```

---

### Task 10: 登录页面

**Files:**
- Create: `frontend/src/components/auth/login-form.tsx`
- Create: `frontend/src/app/login/page.tsx`

**Interfaces:**
- Consumes: `useAuth().login` from Task 9, shadcn/ui components from Task 6
- Produces: 登录页面

- [ ] **Step 1: 创建登录表单组件**

```typescript
// frontend/src/components/auth/login-form.tsx
'use client';

import { useRouter } from 'next/navigation';
import { useState } from 'react';
import { useAuth } from '@/lib/auth-context';
import { ApiError } from '@/types';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import Link from 'next/link';

export function LoginForm() {
  const { login } = useAuth();
  const router = useRouter();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError('');
    if (!email || !password) {
      setError('请填写邮箱和密码');
      return;
    }
    setLoading(true);
    try {
      await login(email, password);
      router.push('/trips');
    } catch (err) {
      if (err instanceof ApiError) {
        setError(err.status === 401 ? '邮箱或密码错误' : err.message);
      } else {
        setError('登录失败，请重试');
      }
    } finally {
      setLoading(false);
    }
  }

  return (
    <Card className="w-full max-w-md">
      <CardHeader className="text-center">
        <CardTitle className="text-2xl">登录 Tripilot</CardTitle>
        <CardDescription>AI 旅行行程规划助手</CardDescription>
      </CardHeader>
      <CardContent>
        <form onSubmit={handleSubmit} className="space-y-4">
          {error && (
            <div className="rounded-md bg-destructive/10 p-3 text-sm text-destructive">
              {error}
            </div>
          )}
          <div className="space-y-2">
            <Label htmlFor="email">邮箱</Label>
            <Input
              id="email"
              type="email"
              placeholder="user@example.com"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              disabled={loading}
            />
          </div>
          <div className="space-y-2">
            <Label htmlFor="password">密码</Label>
            <Input
              id="password"
              type="password"
              placeholder="••••••••"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              disabled={loading}
            />
          </div>
          <Button type="submit" className="w-full" disabled={loading}>
            {loading ? '登录中...' : '登录'}
          </Button>
          <p className="text-center text-sm text-muted-foreground">
            还没有账号？{' '}
            <Link href="/register" className="underline underline-offset-4 hover:text-primary">
              立即注册
            </Link>
          </p>
        </form>
      </CardContent>
    </Card>
  );
}
```

- [ ] **Step 2: 创建登录页面路由**

```typescript
// frontend/src/app/login/page.tsx
import { LoginForm } from '@/components/auth/login-form';

export default function LoginPage() {
  return (
    <div className="flex min-h-screen items-center justify-center bg-muted/50 px-4">
      <LoginForm />
    </div>
  );
}
```

- [ ] **Step 3: 验证 TypeScript 编译**

```bash
cd frontend && npx tsc --noEmit
```
Expected: 无类型错误

- [ ] **Step 4: Commit**

```bash
git add frontend/src/components/auth/login-form.tsx frontend/src/app/login/
git commit -m "feat: add login page"
```

---

### Task 11: 注册页面

**Files:**
- Create: `frontend/src/components/auth/register-form.tsx`
- Create: `frontend/src/app/register/page.tsx`

**Interfaces:**
- Consumes: `useAuth().register` from Task 9, shadcn/ui from Task 6
- Produces: 注册页面

- [ ] **Step 1: 创建注册表单组件**

```typescript
// frontend/src/components/auth/register-form.tsx
'use client';

import { useRouter } from 'next/navigation';
import { useState } from 'react';
import { useAuth } from '@/lib/auth-context';
import { ApiError } from '@/types';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import Link from 'next/link';

export function RegisterForm() {
  const { register } = useAuth();
  const router = useRouter();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [displayName, setDisplayName] = useState('');
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError('');
    if (!email || !password) {
      setError('请填写邮箱和密码');
      return;
    }
    if (password.length < 8) {
      setError('密码长度至少 8 位');
      return;
    }
    setLoading(true);
    try {
      await register(email, password, displayName || undefined);
      router.push('/trips');
    } catch (err) {
      if (err instanceof ApiError) {
        setError(err.status === 409 ? '该邮箱已被注册' : err.message);
      } else {
        setError('注册失败，请重试');
      }
    } finally {
      setLoading(false);
    }
  }

  return (
    <Card className="w-full max-w-md">
      <CardHeader className="text-center">
        <CardTitle className="text-2xl">注册 Tripilot</CardTitle>
        <CardDescription>创建账号，开始规划你的旅行</CardDescription>
      </CardHeader>
      <CardContent>
        <form onSubmit={handleSubmit} className="space-y-4">
          {error && (
            <div className="rounded-md bg-destructive/10 p-3 text-sm text-destructive">
              {error}
            </div>
          )}
          <div className="space-y-2">
            <Label htmlFor="email">邮箱</Label>
            <Input
              id="email"
              type="email"
              placeholder="user@example.com"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              disabled={loading}
            />
          </div>
          <div className="space-y-2">
            <Label htmlFor="displayName">显示名称（选填）</Label>
            <Input
              id="displayName"
              placeholder="你的昵称"
              value={displayName}
              onChange={(e) => setDisplayName(e.target.value)}
              disabled={loading}
            />
          </div>
          <div className="space-y-2">
            <Label htmlFor="password">密码</Label>
            <Input
              id="password"
              type="password"
              placeholder="至少 8 位"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              disabled={loading}
            />
          </div>
          <Button type="submit" className="w-full" disabled={loading}>
            {loading ? '注册中...' : '注册'}
          </Button>
          <p className="text-center text-sm text-muted-foreground">
            已有账号？{' '}
            <Link href="/login" className="underline underline-offset-4 hover:text-primary">
              立即登录
            </Link>
          </p>
        </form>
      </CardContent>
    </Card>
  );
}
```

- [ ] **Step 2: 创建注册页面路由**

```typescript
// frontend/src/app/register/page.tsx
import { RegisterForm } from '@/components/auth/register-form';

export default function RegisterPage() {
  return (
    <div className="flex min-h-screen items-center justify-center bg-muted/50 px-4">
      <RegisterForm />
    </div>
  );
}
```

- [ ] **Step 3: 验证 TypeScript 编译**

```bash
cd frontend && npx tsc --noEmit
```
Expected: 无类型错误

- [ ] **Step 4: Commit**

```bash
git add frontend/src/components/auth/register-form.tsx frontend/src/app/register/
git commit -m "feat: add register page"
```

---

### Task 12: AuthGuard 路由保护

**Files:**
- Create: `frontend/src/components/layout/auth-guard.tsx`

**Interfaces:**
- Consumes: `useAuth()` from Task 9
- Produces: `AuthGuard` 组件，包裹受保护路由

- [ ] **Step 1: 创建 AuthGuard**

```typescript
// frontend/src/components/layout/auth-guard.tsx
'use client';

import { useRouter } from 'next/navigation';
import { useEffect } from 'react';
import { useAuth } from '@/lib/auth-context';

export function AuthGuard({ children }: { children: React.ReactNode }) {
  const { user, isLoading } = useAuth();
  const router = useRouter();

  useEffect(() => {
    if (!isLoading && !user) {
      router.push('/login');
    }
  }, [user, isLoading, router]);

  if (isLoading) {
    return (
      <div className="flex min-h-screen items-center justify-center">
        <div className="h-8 w-8 animate-spin rounded-full border-4 border-muted border-t-primary" />
      </div>
    );
  }

  if (!user) return null;

  return <>{children}</>;
}
```

- [ ] **Step 2: 验证 TypeScript 编译**

```bash
cd frontend && npx tsc --noEmit
```
Expected: 无类型错误

- [ ] **Step 3: Commit**

```bash
git add frontend/src/components/layout/auth-guard.tsx
git commit -m "feat: add AuthGuard route protection"
```

---

### Task 13: Header 组件

**Files:**
- Create: `frontend/src/components/layout/header.tsx`

**Interfaces:**
- Consumes: `useAuth()` from Task 9, shadcn/ui DropdownMenu from Task 6
- Produces: `Header` 组件

- [ ] **Step 1: 创建 Header 组件**

```typescript
// frontend/src/components/layout/header.tsx
'use client';

import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { useAuth } from '@/lib/auth-context';
import { Button } from '@/components/ui/button';
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu';

export function Header() {
  const { user, logout } = useAuth();
  const router = useRouter();

  async function handleLogout() {
    await logout();
    router.push('/login');
  }

  return (
    <header className="sticky top-0 z-50 border-b bg-background">
      <div className="mx-auto flex h-14 max-w-6xl items-center justify-between px-4">
        <Link href="/trips" className="text-lg font-semibold">
          Tripilot
        </Link>
        <DropdownMenu>
          <DropdownMenuTrigger asChild>
            <Button variant="ghost" size="sm">
              {user?.display_name || user?.email}
            </Button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="end">
            <DropdownMenuItem onClick={handleLogout}>退出登录</DropdownMenuItem>
          </DropdownMenuContent>
        </DropdownMenu>
      </div>
    </header>
  );
}
```

- [ ] **Step 2: 验证 TypeScript 编译**

```bash
cd frontend && npx tsc --noEmit
```
Expected: 无类型错误

- [ ] **Step 3: Commit**

```bash
git add frontend/src/components/layout/header.tsx
git commit -m "feat: add Header component"
```

---

### Task 14: trips 受保护布局

**Files:**
- Create: `frontend/src/app/trips/layout.tsx`

**Interfaces:**
- Consumes: `AuthGuard` from Task 12, `Header` from Task 13
- Produces: trips 区域受保护布局

- [ ] **Step 1: 创建 trips 布局**

```typescript
// frontend/src/app/trips/layout.tsx
import { AuthGuard } from '@/components/layout/auth-guard';
import { Header } from '@/components/layout/header';

export default function TripsLayout({ children }: { children: React.ReactNode }) {
  return (
    <AuthGuard>
      <Header />
      <main className="mx-auto max-w-6xl px-4 py-6">{children}</main>
    </AuthGuard>
  );
}
```

- [ ] **Step 2: 验证 TypeScript 编译**

```bash
cd frontend && npx tsc --noEmit
```
Expected: 无类型错误

- [ ] **Step 3: Commit**

```bash
git add frontend/src/app/trips/layout.tsx
git commit -m "feat: add protected trips layout"
```

---

### Task 15: StatusBadge 组件

**Files:**
- Create: `frontend/src/components/trips/status-badge.tsx`

**Interfaces:**
- Produces: `StatusBadge` 组件，根据状态显示不同颜色

- [ ] **Step 1: 创建 StatusBadge 组件**

```typescript
// frontend/src/components/trips/status-badge.tsx
import { Badge } from '@/components/ui/badge';

const statusConfig: Record<string, { label: string; variant: 'default' | 'secondary' | 'outline' | 'destructive' }> = {
  generating: { label: '生成中', variant: 'secondary' },
  draft: { label: '草稿', variant: 'outline' },
  confirmed: { label: '已确认', variant: 'default' },
  archived: { label: '已归档', variant: 'secondary' },
  deleted: { label: '已删除', variant: 'destructive' },
  failed: { label: '生成失败', variant: 'destructive' },
};

export function StatusBadge({ status }: { status: string }) {
  const config = statusConfig[status] || { label: status, variant: 'outline' as const };
  return <Badge variant={config.variant}>{config.label}</Badge>;
}
```

- [ ] **Step 2: 验证 TypeScript 编译**

```bash
cd frontend && npx tsc --noEmit
```
Expected: 无类型错误

- [ ] **Step 3: Commit**

```bash
git add frontend/src/components/trips/status-badge.tsx
git commit -m "feat: add StatusBadge component"
```

---

### Task 16: 工具函数

**Files:**
- Create: `frontend/src/lib/utils.ts`

**Interfaces:**
- Produces: `formatDateRange`, `daysBetween`, `formatDate` 等工具函数

- [ ] **Step 1: 创建工具函数**

```typescript
// frontend/src/lib/utils.ts

export function formatDate(dateStr: string): string {
  const d = new Date(dateStr);
  return d.toLocaleDateString('zh-CN', { month: 'long', day: 'numeric' });
}

export function formatDateRange(start: string, end: string): string {
  return `${formatDate(start)} - ${formatDate(end)}`;
}

export function daysBetween(start: string, end: string): number {
  const s = new Date(start);
  const e = new Date(end);
  return Math.ceil((e.getTime() - s.getTime()) / (1000 * 60 * 60 * 24)) + 1;
}

export function formatFullDate(dateStr: string): string {
  const d = new Date(dateStr);
  const weekdays = ['周日', '周一', '周二', '周三', '周四', '周五', '周六'];
  return `${d.getFullYear()}年${d.getMonth() + 1}月${d.getDate()}日 ${weekdays[d.getDay()]}`;
}
```

- [ ] **Step 2: 验证 TypeScript 编译**

```bash
cd frontend && npx tsc --noEmit
```
Expected: 无类型错误

- [ ] **Step 3: Commit**

```bash
git add frontend/src/lib/utils.ts
git commit -m "feat: add date utility functions"
```

---

### Task 17: TripCard 组件 + 行程列表页

**Files:**
- Create: `frontend/src/components/trips/trip-card.tsx`
- Modify: `frontend/src/app/trips/page.tsx`

**Interfaces:**
- Consumes: `Trip` type from Task 7, `StatusBadge` from Task 15, `utils` from Task 16
- Produces: 行程卡片 + 列表页

- [ ] **Step 1: 创建 TripCard 组件**

```typescript
// frontend/src/components/trips/trip-card.tsx
import Link from 'next/link';
import { Trip } from '@/types';
import { StatusBadge } from '@/components/trips/status-badge';
import { formatDateRange, daysBetween } from '@/lib/utils';
import { Card, CardContent } from '@/components/ui/card';

export function TripCard({ trip }: { trip: Trip }) {
  const days = daysBetween(trip.date_range.start_date, trip.date_range.end_date);

  return (
    <Link href={`/trips/${trip.id}`}>
      <Card className="transition-shadow hover:shadow-md">
        <CardContent className="p-4">
          <div className="flex items-start justify-between">
            <div>
              <h3 className="text-lg font-semibold">{trip.destination.city}</h3>
              <p className="text-sm text-muted-foreground">{trip.destination.country}</p>
            </div>
            <StatusBadge status={trip.status} />
          </div>
          <div className="mt-3 space-y-1">
            <p className="text-sm text-muted-foreground">
              {formatDateRange(trip.date_range.start_date, trip.date_range.end_date)}
              <span className="ml-2">· {days} 天</span>
            </p>
            {trip.preferences.interests.length > 0 && (
              <div className="flex flex-wrap gap-1">
                {trip.preferences.interests.map((interest) => (
                  <span
                    key={interest}
                    className="rounded-full bg-muted px-2 py-0.5 text-xs text-muted-foreground"
                  >
                    {interest}
                  </span>
                ))}
              </div>
            )}
          </div>
        </CardContent>
      </Card>
    </Link>
  );
}
```

- [ ] **Step 2: 创建行程列表页**

```typescript
// frontend/src/app/trips/page.tsx
import Link from 'next/link';
import { Trip } from '@/types';
import { TripCard } from '@/components/trips/trip-card';
import { Button } from '@/components/ui/button';

const API_BASE = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000/api/v1';

async function getTrips(): Promise<Trip[]> {
  try {
    const res = await fetch(`${API_BASE}/trips`, {
      credentials: 'include',
      headers: { 'Content-Type': 'application/json' },
      cache: 'no-store',
    });
    if (!res.ok) return [];
    return res.json();
  } catch {
    return [];
  }
}

export default async function TripsPage() {
  const trips = await getTrips();

  return (
    <div>
      <div className="mb-6 flex items-center justify-between">
        <h1 className="text-2xl font-bold">我的行程</h1>
        <Link href="/trips/new">
          <Button>+ 创建行程</Button>
        </Link>
      </div>

      {trips.length === 0 ? (
        <div className="flex flex-col items-center justify-center rounded-lg border border-dashed py-16">
          <p className="text-muted-foreground">还没有行程</p>
          <Link href="/trips/new" className="mt-2">
            <Button variant="outline">创建第一个行程</Button>
          </Link>
        </div>
      ) : (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {trips.map((trip) => (
            <TripCard key={trip.id} trip={trip} />
          ))}
        </div>
      )}
    </div>
  );
}
```

- [ ] **Step 3: 验证 TypeScript 编译**

```bash
cd frontend && npx tsc --noEmit
```
Expected: 无类型错误

- [ ] **Step 4: Commit**

```bash
git add frontend/src/components/trips/trip-card.tsx frontend/src/app/trips/page.tsx
git commit -m "feat: add trip list page with trip cards"
```

---

### Task 18: 创建行程页

**Files:**
- Create: `frontend/src/components/trips/trip-form.tsx`
- Create: `frontend/src/app/trips/new/page.tsx`

**Interfaces:**
- Consumes: `api.trips.create` from Task 8, shadcn/ui components from Task 6
- Produces: 创建行程表单页

- [ ] **Step 1: 创建 TripForm 组件**

```typescript
// frontend/src/components/trips/trip-form.tsx
'use client';

import { useRouter } from 'next/navigation';
import { useState } from 'react';
import { api } from '@/lib/api';
import { ApiError, CreateTripRequest } from '@/types';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';

const INTEREST_OPTIONS = ['美食', '历史', '购物', '自然', '艺术', '运动', '音乐', '科技'];
const BUDGET_OPTIONS = [
  { value: 'budget', label: '经济' },
  { value: 'medium', label: '中等' },
  { value: 'luxury', label: '高端' },
];
const PACE_OPTIONS = [
  { value: 'relaxed', label: '悠闲' },
  { value: 'moderate', label: '适中' },
  { value: 'intensive', label: '紧凑' },
];
const ACCOMMODATION_OPTIONS = [
  { value: 'hotel', label: '酒店' },
  { value: 'hostel', label: '青旅' },
  { value: 'bnb', label: '民宿' },
];

export function TripForm() {
  const router = useRouter();
  const [city, setCity] = useState('');
  const [country, setCountry] = useState('');
  const [region, setRegion] = useState('');
  const [startDate, setStartDate] = useState('');
  const [endDate, setEndDate] = useState('');
  const [interests, setInterests] = useState<string[]>([]);
  const [budget, setBudget] = useState('medium');
  const [pace, setPace] = useState('moderate');
  const [accommodation, setAccommodation] = useState('');
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);

  function toggleInterest(interest: string) {
    setInterests((prev) =>
      prev.includes(interest) ? prev.filter((i) => i !== interest) : [...prev, interest],
    );
  }

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError('');
    if (!city || !country) {
      setError('请填写城市和国家');
      return;
    }
    if (!startDate || !endDate) {
      setError('请选择日期');
      return;
    }

    const data: CreateTripRequest = {
      destination: { city, country, region: region || undefined },
      date_range: { start_date: startDate, end_date: endDate },
      preferences: {
        interests,
        budget_level: budget,
        pace,
        accommodation_type: accommodation || undefined,
      },
    };

    setLoading(true);
    try {
      const trip = await api.trips.create(data);
      router.push(`/trips/${trip.id}`);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : '创建失败，请重试');
    } finally {
      setLoading(false);
    }
  }

  if (loading) {
    return (
      <div className="flex flex-col items-center justify-center py-24">
        <div className="h-8 w-8 animate-spin rounded-full border-4 border-muted border-t-primary" />
        <p className="mt-4 text-muted-foreground">AI 正在生成行程...</p>
      </div>
    );
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>创建新行程</CardTitle>
      </CardHeader>
      <CardContent>
        <form onSubmit={handleSubmit} className="space-y-6">
          {error && (
            <div className="rounded-md bg-destructive/10 p-3 text-sm text-destructive">{error}</div>
          )}

          {/* 目的地 */}
          <div className="space-y-3">
            <h3 className="font-medium">目的地</h3>
            <div className="grid gap-3 sm:grid-cols-3">
              <div className="space-y-1.5">
                <Label htmlFor="city">城市 *</Label>
                <Input id="city" placeholder="东京" value={city} onChange={(e) => setCity(e.target.value)} />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="country">国家 *</Label>
                <Input id="country" placeholder="日本" value={country} onChange={(e) => setCountry(e.target.value)} />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="region">区域</Label>
                <Input id="region" placeholder="关东" value={region} onChange={(e) => setRegion(e.target.value)} />
              </div>
            </div>
          </div>

          {/* 日期 */}
          <div className="space-y-3">
            <h3 className="font-medium">日期</h3>
            <div className="grid gap-3 sm:grid-cols-2">
              <div className="space-y-1.5">
                <Label htmlFor="startDate">开始日期</Label>
                <Input id="startDate" type="date" value={startDate} onChange={(e) => setStartDate(e.target.value)} />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="endDate">结束日期</Label>
                <Input id="endDate" type="date" value={endDate} onChange={(e) => setEndDate(e.target.value)} />
              </div>
            </div>
          </div>

          {/* 偏好 */}
          <div className="space-y-3">
            <h3 className="font-medium">偏好</h3>

            <div className="space-y-1.5">
              <Label>兴趣</Label>
              <div className="flex flex-wrap gap-2">
                {INTEREST_OPTIONS.map((interest) => (
                  <button
                    key={interest}
                    type="button"
                    onClick={() => toggleInterest(interest)}
                    className={`rounded-full px-3 py-1 text-sm border transition-colors ${
                      interests.includes(interest)
                        ? 'bg-primary text-primary-foreground border-primary'
                        : 'bg-background text-muted-foreground border-input hover:border-primary'
                    }`}
                  >
                    {interest}
                  </button>
                ))}
              </div>
            </div>

            <div className="grid gap-4 sm:grid-cols-3">
              <div className="space-y-1.5">
                <Label>预算</Label>
                <div className="flex flex-wrap gap-2">
                  {BUDGET_OPTIONS.map((opt) => (
                    <button
                      key={opt.value}
                      type="button"
                      onClick={() => setBudget(opt.value)}
                      className={`rounded-full px-3 py-1 text-sm border transition-colors ${
                        budget === opt.value
                          ? 'bg-primary text-primary-foreground border-primary'
                          : 'bg-background text-muted-foreground border-input hover:border-primary'
                      }`}
                    >
                      {opt.label}
                    </button>
                  ))}
                </div>
              </div>

              <div className="space-y-1.5">
                <Label>节奏</Label>
                <div className="flex flex-wrap gap-2">
                  {PACE_OPTIONS.map((opt) => (
                    <button
                      key={opt.value}
                      type="button"
                      onClick={() => setPace(opt.value)}
                      className={`rounded-full px-3 py-1 text-sm border transition-colors ${
                        pace === opt.value
                          ? 'bg-primary text-primary-foreground border-primary'
                          : 'bg-background text-muted-foreground border-input hover:border-primary'
                      }`}
                    >
                      {opt.label}
                    </button>
                  ))}
                </div>
              </div>

              <div className="space-y-1.5">
                <Label>住宿</Label>
                <div className="flex flex-wrap gap-2">
                  {ACCOMMODATION_OPTIONS.map((opt) => (
                    <button
                      key={opt.value}
                      type="button"
                      onClick={() => setAccommodation(accommodation === opt.value ? '' : opt.value)}
                      className={`rounded-full px-3 py-1 text-sm border transition-colors ${
                        accommodation === opt.value
                          ? 'bg-primary text-primary-foreground border-primary'
                          : 'bg-background text-muted-foreground border-input hover:border-primary'
                      }`}
                    >
                      {opt.label}
                    </button>
                  ))}
                </div>
              </div>
            </div>
          </div>

          <Button type="submit" className="w-full" size="lg">
            生成行程
          </Button>
        </form>
      </CardContent>
    </Card>
  );
}
```

- [ ] **Step 2: 创建页面路由**

```typescript
// frontend/src/app/trips/new/page.tsx
import { TripForm } from '@/components/trips/trip-form';

export default function NewTripPage() {
  return <TripForm />;
}
```

- [ ] **Step 3: 验证 TypeScript 编译**

```bash
cd frontend && npx tsc --noEmit
```
Expected: 无类型错误

- [ ] **Step 4: Commit**

```bash
git add frontend/src/components/trips/trip-form.tsx frontend/src/app/trips/new/
git commit -m "feat: add create trip page"
```

---

### Task 19: TripItemCard + DayTimeline + 行程详情页

**Files:**
- Create: `frontend/src/components/trips/trip-item-card.tsx`
- Create: `frontend/src/components/trips/day-timeline.tsx`
- Create: `frontend/src/app/trips/[id]/page.tsx`

**Interfaces:**
- Consumes: `Trip` type from Task 7, `StatusBadge` from Task 15, `utils` from Task 16
- Produces: 行程详情页（垂直时间线）

- [ ] **Step 1: 创建 TripItemCard 组件**

```typescript
// frontend/src/components/trips/trip-item-card.tsx
import { TripItem } from '@/types';

const typeIcons: Record<string, string> = {
  attraction: '🏛',
  restaurant: '🍽',
  transport: '🚌',
  hotel: '🏨',
  activity: '🎯',
};

export function TripItemCard({ item }: { item: TripItem }) {
  const icon = typeIcons[item.type] || '📍';

  return (
    <div className="rounded-lg border bg-card p-3">
      <div className="flex items-start gap-2">
        <span className="text-lg">{icon}</span>
        <div className="min-w-0 flex-1">
          <h5 className="font-medium">{item.name}</h5>
          {item.description && (
            <p className="mt-0.5 text-sm text-muted-foreground">{item.description}</p>
          )}
          {item.location && (
            <p className="mt-1 text-xs text-muted-foreground">
              📍 {typeof item.location === 'object' && item.location !== null
                ? (item.location as Record<string, string>).address || JSON.stringify(item.location)
                : ''}
            </p>
          )}
        </div>
        {item.start_time && item.end_time && (
          <span className="shrink-0 text-xs text-muted-foreground">
            {item.start_time} - {item.end_time}
          </span>
        )}
      </div>
    </div>
  );
}
```

- [ ] **Step 2: 创建 DayTimeline 组件**

```typescript
// frontend/src/components/trips/day-timeline.tsx
import { Day } from '@/types';
import { TripItemCard } from '@/components/trips/trip-item-card';
import { formatFullDate } from '@/lib/utils';

export function DayTimeline({ day }: { day: Day }) {
  return (
    <div className="relative">
      <div className="mb-4 flex items-center gap-3">
        <div className="flex h-8 w-8 items-center justify-center rounded-full bg-primary text-sm font-medium text-primary-foreground">
          {day.day_number}
        </div>
        <h3 className="text-lg font-semibold">
          Day {day.day_number}
          {day.date && (
            <span className="ml-2 text-sm font-normal text-muted-foreground">
              {formatFullDate(day.date)}
            </span>
          )}
        </h3>
      </div>
      <div className="ml-4 border-l-2 pl-6 space-y-3">
        {day.items.map((item) => (
          <div key={item.id} className="relative">
            <span className="absolute -left-[31px] top-3 text-xs text-muted-foreground">
              {item.start_time || '--:--'}
            </span>
            <TripItemCard item={item} />
          </div>
        ))}
        {day.items.length === 0 && (
          <p className="text-sm text-muted-foreground">暂无安排</p>
        )}
      </div>
    </div>
  );
}
```

- [ ] **Step 3: 创建行程详情页**

```typescript
// frontend/src/app/trips/[id]/page.tsx
import Link from 'next/link';
import { Trip } from '@/types';
import { StatusBadge } from '@/components/trips/status-badge';
import { DayTimeline } from '@/components/trips/day-timeline';
import { formatDateRange, daysBetween } from '@/lib/utils';
import { Button } from '@/components/ui/button';
import { DeleteButton } from '@/components/trips/delete-button';
import { notFound } from 'next/navigation';

const API_BASE = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000/api/v1';

async function getTrip(id: string): Promise<Trip | null> {
  try {
    const res = await fetch(`${API_BASE}/trips/${id}`, {
      credentials: 'include',
      headers: { 'Content-Type': 'application/json' },
      cache: 'no-store',
    });
    if (!res.ok) return null;
    return res.json();
  } catch {
    return null;
  }
}

export default async function TripDetailPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const trip = await getTrip(id);
  if (!trip) notFound();

  const days = daysBetween(trip.date_range.start_date, trip.date_range.end_date);

  return (
    <div>
      {/* 返回链接 */}
      <Link href="/trips" className="mb-4 inline-block text-sm text-muted-foreground hover:text-primary">
        ← 我的行程
      </Link>

      {/* 行程概览 */}
      <div className="mb-6 flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold">
            {trip.destination.city} · {trip.destination.country}
          </h1>
          <p className="mt-1 text-muted-foreground">
            {formatDateRange(trip.date_range.start_date, trip.date_range.end_date)} · {days} 天
          </p>
          <div className="mt-2 flex flex-wrap gap-2">
            <StatusBadge status={trip.status} />
            <span className="rounded-full bg-muted px-2 py-0.5 text-xs text-muted-foreground">
              {trip.preferences.budget_level === 'budget' ? '经济' : trip.preferences.budget_level === 'luxury' ? '高端' : '中等'}预算
            </span>
            <span className="rounded-full bg-muted px-2 py-0.5 text-xs text-muted-foreground">
              {trip.preferences.pace === 'relaxed' ? '悠闲' : trip.preferences.pace === 'intensive' ? '紧凑' : '适中'}节奏
            </span>
            {trip.preferences.interests.map((i) => (
              <span key={i} className="rounded-full bg-muted px-2 py-0.5 text-xs text-muted-foreground">
                {i}
              </span>
            ))}
          </div>
        </div>

        <div className="flex gap-2">
          <Link href={`/trips/${trip.id}/edit`}>
            <Button variant="outline" size="sm">编辑</Button>
          </Link>
          <DeleteButton tripId={trip.id} />
        </div>
      </div>

      {/* 日时间线 */}
      <div className="space-y-8">
        {trip.days.map((day) => (
          <DayTimeline key={day.id} day={day} />
        ))}
      </div>
    </div>
  );
}
```

- [ ] **Step 4: 创建 DeleteButton 组件**

```typescript
// frontend/src/components/trips/delete-button.tsx
'use client';

import { useRouter } from 'next/navigation';
import { useState } from 'react';
import { api } from '@/lib/api';
import { Button } from '@/components/ui/button';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from '@/components/ui/dialog';

export function DeleteButton({ tripId }: { tripId: string }) {
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const [loading, setLoading] = useState(false);

  async function handleDelete() {
    setLoading(true);
    try {
      await api.trips.delete(tripId);
      router.push('/trips');
      router.refresh();
    } catch {
      setLoading(false);
    }
  }

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <Button variant="destructive" size="sm">删除</Button>
      </DialogTrigger>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>确认删除</DialogTitle>
          <DialogDescription>删除后无法恢复，确定要删除这个行程吗？</DialogDescription>
        </DialogHeader>
        <DialogFooter>
          <Button variant="outline" onClick={() => setOpen(false)}>取消</Button>
          <Button variant="destructive" onClick={handleDelete} disabled={loading}>
            {loading ? '删除中...' : '确认删除'}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
```

- [ ] **Step 5: 验证 TypeScript 编译**

```bash
cd frontend && npx tsc --noEmit
```
Expected: 无类型错误

- [ ] **Step 6: Commit**

```bash
git add frontend/src/components/trips/trip-item-card.tsx frontend/src/components/trips/day-timeline.tsx frontend/src/components/trips/delete-button.tsx frontend/src/app/trips/\[id\]/page.tsx
git commit -m "feat: add trip detail page with day timeline"
```

---

### Task 20: 编辑行程页

**Files:**
- Create: `frontend/src/app/trips/[id]/edit/page.tsx`

**Interfaces:**
- Consumes: `api.trips.get`, `api.trips.update` from Task 8, `StatusBadge` from Task 15
- Produces: 编辑行程页（状态修改 + 天数只读）

- [ ] **Step 1: 创建编辑页**

```typescript
// frontend/src/app/trips/[id]/edit/page.tsx
'use client';

import { useParams, useRouter } from 'next/navigation';
import { useEffect, useState } from 'react';
import Link from 'next/link';
import { api } from '@/lib/api';
import { Trip, ApiError } from '@/types';
import { StatusBadge } from '@/components/trips/status-badge';
import { DayTimeline } from '@/components/trips/day-timeline';
import { Button } from '@/components/ui/button';
import { Label } from '@/components/ui/label';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';

const STATUS_OPTIONS = ['draft', 'confirmed', 'archived'];

export default function EditTripPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const [trip, setTrip] = useState<Trip | null>(null);
  const [status, setStatus] = useState('');
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);
  const [fetching, setFetching] = useState(true);

  useEffect(() => {
    api.trips.get(id).then((t) => {
      setTrip(t);
      setStatus(t.status);
      setFetching(false);
    }).catch(() => {
      setError('加载行程失败');
      setFetching(false);
    });
  }, [id]);

  async function handleSave() {
    setError('');
    setLoading(true);
    try {
      await api.trips.update(id, { status });
      router.push(`/trips/${id}`);
      router.refresh();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : '保存失败');
    } finally {
      setLoading(false);
    }
  }

  if (fetching) {
    return (
      <div className="flex items-center justify-center py-24">
        <div className="h-8 w-8 animate-spin rounded-full border-4 border-muted border-t-primary" />
      </div>
    );
  }

  if (!trip) {
    return <p className="text-destructive">{error || '行程不存在'}</p>;
  }

  return (
    <div>
      <div className="mb-6 flex items-center justify-between">
        <Link href={`/trips/${id}`} className="text-sm text-muted-foreground hover:text-primary">
          ← 返回详情
        </Link>
        <Button onClick={handleSave} disabled={loading}>
          {loading ? '保存中...' : '保存'}
        </Button>
      </div>

      <Card className="mb-6">
        <CardHeader>
          <CardTitle>
            编辑行程 · {trip.destination.city}
          </CardTitle>
        </CardHeader>
        <CardContent>
          {error && (
            <div className="mb-4 rounded-md bg-destructive/10 p-3 text-sm text-destructive">{error}</div>
          )}
          <div className="space-y-1.5">
            <Label>状态</Label>
            <div className="flex gap-2">
              {STATUS_OPTIONS.map((opt) => (
                <button
                  key={opt}
                  type="button"
                  onClick={() => setStatus(opt)}
                  className={`rounded-full px-3 py-1 text-sm border transition-colors ${
                    status === opt
                      ? 'bg-primary text-primary-foreground border-primary'
                      : 'bg-background text-muted-foreground border-input hover:border-primary'
                  }`}
                >
                  <StatusBadge status={opt} />
                </button>
              ))}
            </div>
          </div>
        </CardContent>
      </Card>

      {/* 天数只读展示 */}
      <div className="space-y-8">
        {trip.days.map((day) => (
          <DayTimeline key={day.id} day={day} />
        ))}
      </div>
    </div>
  );
}
```

- [ ] **Step 2: 验证 TypeScript 编译**

```bash
cd frontend && npx tsc --noEmit
```
Expected: 无类型错误

- [ ] **Step 3: Commit**

```bash
git add frontend/src/app/trips/\[id\]/edit/
git commit -m "feat: add edit trip page with status control"
```

---

### Task 21: 根页面重定向 + 根布局

**Files:**
- Modify: `frontend/src/app/page.tsx`
- Modify: `frontend/src/app/layout.tsx`

**Interfaces:**
- Consumes: `AuthProvider` from Task 9, `Toaster` from Task 6
- Produces: 根布局 + 首页重定向

- [ ] **Step 1: 更新根布局**

```typescript
// frontend/src/app/layout.tsx
import type { Metadata } from 'next';
import { AuthProvider } from '@/lib/auth-context';
import { Toaster } from '@/components/ui/toaster';
import './globals.css';

export const metadata: Metadata = {
  title: 'Tripilot',
  description: 'AI 旅行行程规划助手',
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="zh-CN">
      <body className="min-h-screen bg-background font-sans antialiased">
        <AuthProvider>
          {children}
          <Toaster />
        </AuthProvider>
      </body>
    </html>
  );
}
```

- [ ] **Step 2: 更新根页面重定向**

```typescript
// frontend/src/app/page.tsx
import { redirect } from 'next/navigation';

export default function Home() {
  redirect('/trips');
}
```

- [ ] **Step 3: 验证 TypeScript 编译**

```bash
cd frontend && npx tsc --noEmit
```
Expected: 无类型错误

- [ ] **Step 4: Commit**

```bash
git add frontend/src/app/layout.tsx frontend/src/app/page.tsx
git commit -m "feat: add root layout with AuthProvider and redirect"
```

---

### Task 22: 前端测试

**Files:**
- Create: `frontend/src/__tests__/lib/api.test.ts`
- Create: `frontend/src/__tests__/components/trip-card.test.tsx`
- Create: `frontend/src/__tests__/components/status-badge.test.tsx`

**Interfaces:**
- Consumes: types from Task 7, API client from Task 8, components from Tasks 15, 17
- Produces: 测试覆盖关键组件和 API client

- [ ] **Step 1: API client 测试**

```typescript
// frontend/src/__tests__/lib/api.test.ts
import { describe, it, expect, vi, beforeEach } from 'vitest';

// Mock global fetch
const mockFetch = vi.fn();
vi.stubGlobal('fetch', mockFetch);

describe('api client', () => {
  beforeEach(() => {
    mockFetch.mockReset();
  });

  it('sends credentials: include on every request', async () => {
    mockFetch.mockResolvedValueOnce({
      ok: true,
      status: 200,
      json: () => Promise.resolve([{ id: '1', destination: { city: 'Tokyo' } }]),
    });

    // Dynamic import to use the mocked fetch
    const { api } = await import('@/lib/api');
    await api.trips.list();

    expect(mockFetch).toHaveBeenCalledWith(
      expect.stringContaining('/trips'),
      expect.objectContaining({ credentials: 'include' }),
    );
  });

  it('throws ApiError on non-2xx response', async () => {
    mockFetch.mockResolvedValueOnce({
      ok: false,
      status: 404,
      json: () => Promise.resolve({ message: 'Not found', error: 'trip_not_found' }),
    });

    const { api } = await import('@/lib/api');
    await expect(api.trips.get('bad-id')).rejects.toMatchObject({
      name: 'ApiError',
      status: 404,
      message: 'Not found',
    });
  });
});
```

- [ ] **Step 2: StatusBadge 组件测试**

```typescript
// frontend/src/__tests__/components/status-badge.test.tsx
import { describe, it, expect } from 'vitest';
import { render, screen } from '@testing-library/react';
import { StatusBadge } from '@/components/trips/status-badge';

describe('StatusBadge', () => {
  it('renders draft status in Chinese', () => {
    render(<StatusBadge status="draft" />);
    expect(screen.getByText('草稿')).toBeDefined();
  });

  it('renders confirmed status in Chinese', () => {
    render(<StatusBadge status="confirmed" />);
    expect(screen.getByText('已确认')).toBeDefined();
  });

  it('renders generating status in Chinese', () => {
    render(<StatusBadge status="generating" />);
    expect(screen.getByText('生成中')).toBeDefined();
  });

  it('renders unknown status as-is', () => {
    render(<StatusBadge status="unknown" />);
    expect(screen.getByText('unknown')).toBeDefined();
  });
});
```

- [ ] **Step 3: TripCard 组件测试**

```typescript
// frontend/src/__tests__/components/trip-card.test.tsx
import { describe, it, expect } from 'vitest';
import { render, screen } from '@testing-library/react';
import { TripCard } from '@/components/trips/trip-card';
import { Trip } from '@/types';

const mockTrip: Trip = {
  id: '1',
  destination: { city: '东京', country: '日本' },
  date_range: { start_date: '2026-09-01', end_date: '2026-09-05' },
  preferences: { interests: ['美食', '历史'], budget_level: 'medium', pace: 'moderate' },
  status: 'draft',
  days: [],
};

describe('TripCard', () => {
  it('renders city and country', () => {
    render(<TripCard trip={mockTrip} />);
    expect(screen.getByText('东京')).toBeDefined();
    expect(screen.getByText('日本')).toBeDefined();
  });

  it('renders status badge', () => {
    render(<TripCard trip={mockTrip} />);
    expect(screen.getByText('草稿')).toBeDefined();
  });

  it('renders interest tags', () => {
    render(<TripCard trip={mockTrip} />);
    expect(screen.getByText('美食')).toBeDefined();
    expect(screen.getByText('历史')).toBeDefined();
  });
});
```

- [ ] **Step 4: 运行测试**

```bash
cd frontend && npm test
```
Expected: 全部 PASS

- [ ] **Step 5: Commit**

```bash
git add frontend/src/__tests__/ frontend/vitest.config.ts
git commit -m "test: add frontend unit tests for API client and components"
```

---

### Task 23: 端到端验证

- [ ] **Step 1: 启动后端**

```bash
cd backend && docker-compose up -d && uv run uvicorn src.main:app --reload
```

- [ ] **Step 2: 启动前端**

```bash
cd frontend && npm run dev
```

- [ ] **Step 3: 手动验证完整流程**
  - 访问 http://localhost:3000，应重定向到 /login
  - 注册新账号 → 自动登录 → 跳转 /trips（空状态）
  - 点击"创建行程" → 填写东京/日本/5天/美食+历史 → 提交
  - 等待 AI 生成 → 跳转详情页 → 查看时间线
  - 返回列表 → 已有行程卡片
  - 进入详情 → 点击编辑 → 改状态为"已确认" → 保存
  - 删除行程 → 确认对话框 → 返回空列表
  - 退出登录 → 回到登录页

- [ ] **Step 4: 验证错误场景**
  - 空表单提交 → 显示错误提示
  - 错误密码登录 → 显示"邮箱或密码错误"
  - 已注册邮箱 → 显示"该邮箱已被注册"
  - 直接访问 /trips（未登录）→ 重定向 /login

- [ ] **Step 5: 运行所有测试**

```bash
cd backend && uv run pytest tests/e2e/ -v
cd frontend && npm test
```
Expected: 全部 PASS

- [ ] **Step 6: Commit**

```bash
git add -A
git commit -m "chore: final integration verification"
```