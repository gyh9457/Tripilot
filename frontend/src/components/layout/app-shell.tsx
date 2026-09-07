// frontend/src/components/layout/app-shell.tsx
'use client';

import { Suspense } from 'react';
import { useAuth } from '@/lib/auth-context';
import { AppSidebar } from '@/components/layout/app-sidebar';

// 侧边栏仅已登录时渲染；未登录只渲染内容区（登录/注册页形态不变）。
// app-sidebar-ui 3.1：默认侧边栏槽为主导航侧边栏；原先的 sidebar 槽随行程页嵌套外壳一并移除，
// 全站侧边栏统一由根布局的本组件提供。
export function AppShell({ children }: { children: React.ReactNode }) {
  const { user, isLoading } = useAuth();

  if (isLoading || !user) {
    return <>{children}</>;
  }

  return (
    <div className="flex min-h-screen">
      {/* 侧边栏用 useSearchParams 判定选中态，需 Suspense 边界 */}
      <Suspense fallback={null}>
        <AppSidebar />
      </Suspense>
      <div className="flex-1 overflow-y-auto">{children}</div>
    </div>
  );
}
