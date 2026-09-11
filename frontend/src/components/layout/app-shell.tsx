// frontend/src/components/layout/app-shell.tsx
'use client';

import { Suspense } from 'react';
import { usePathname } from 'next/navigation';
import { useAuth } from '@/lib/auth-context';
import { AppSidebar } from '@/components/layout/app-sidebar';

// 认证页不呈现侧边栏。根布局包裹全站，若仅以登录态判定，已登录用户访问 /login
// 时侧边栏会被挂上，与「登录/注册页形态不变」冲突。
const AUTH_ROUTES = ['/login', '/register'];

// app-sidebar-ui 3.1：默认侧边栏槽为主导航侧边栏；原先的 sidebar 槽随行程页嵌套外壳一并移除，
// 全站侧边栏统一由根布局的本组件提供。
export function AppShell({ children }: { children: React.ReactNode }) {
  const { user, isLoading } = useAuth();
  const pathname = usePathname();

  if (isLoading || !user || AUTH_ROUTES.includes(pathname)) {
    return <>{children}</>;
  }

  return (
    // 根因修复：必须是「固定视口高度」的 app shell，才能让右侧内容区成为真正的滚动容器。
    // 原 min-h-screen 会随内容撑高（无上界），导致 flex-1 内容区与下游所有 h-full 都解析成
    // 「随内容高」而非视口高，overflow-y-auto / min-h-0 永远无法触发滚动——表现为整块右侧
    // 被撑高、输入框被推走。侧边栏本身已用 h-screen + 内部 min-h-0 自滚，与此配合。
    <div className="flex h-screen">
      {/* 侧边栏用 useSearchParams 判定选中态，需 Suspense 边界 */}
      <Suspense fallback={null}>
        <AppSidebar />
      </Suspense>
      <div className="flex-1 min-h-0 overflow-y-auto">{children}</div>
    </div>
  );
}
