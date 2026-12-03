// frontend/src/components/layout/app-shell.tsx
'use client';

import { useEffect } from 'react';
import { usePathname } from 'next/navigation';
import { useAuth } from '@/lib/auth-context';
import { useNarrowViewport } from '@/lib/use-narrow-viewport';
import { AppSidebar } from '@/components/layout/app-sidebar';
import { MobileNavigation } from '@/components/layout/mobile-navigation';

// 认证页不呈现侧边栏。根布局包裹全站，若仅以登录态判定，已登录用户访问 /login
// 时侧边栏会被挂上，与「登录/注册页形态不变」冲突。
const AUTH_ROUTES = ['/login', '/register'];

// app-sidebar-ui 3.1：默认侧边栏槽为主导航侧边栏；原先的 sidebar 槽随行程页嵌套外壳一并移除，
// 全站侧边栏统一由根布局的本组件提供。
export function AppShell({ children }: { children: React.ReactNode }) {
  const { user, isLoading } = useAuth();
  const pathname = usePathname();
  const narrow = useNarrowViewport();
  const showShell = !isLoading && Boolean(user) && !AUTH_ROUTES.includes(pathname);

  useEffect(() => {
    const viewport = window.visualViewport;
    if (!showShell || !narrow || !viewport) return;
    const style = document.documentElement.style;
    const fitViewport = () => {
      // Keep pinch-to-zoom native. At scale 1 the visible height can shrink around the keyboard.
      if (viewport.scale !== 1) return;
      style.setProperty('--tripilot-viewport-height', `${viewport.height}px`);
      style.setProperty('--tripilot-viewport-top', `${viewport.offsetTop}px`);
    };
    fitViewport();
    viewport.addEventListener('resize', fitViewport);
    viewport.addEventListener('scroll', fitViewport);
    return () => {
      viewport.removeEventListener('resize', fitViewport);
      viewport.removeEventListener('scroll', fitViewport);
      style.removeProperty('--tripilot-viewport-height');
      style.removeProperty('--tripilot-viewport-top');
    };
  }, [narrow, showShell]);

  if (!showShell) {
    return <>{children}</>;
  }

  return (
    // 约束外壳高度，让会话和侧栏各自滚动，避免长消息把输入区推出视口。
    <div className="tripilot-app-shell flex h-screen max-md:flex-col">
      {narrow ? <MobileNavigation key={pathname} /> : <AppSidebar />}
      <div className="min-h-0 min-w-0 flex-1 overflow-y-auto">{children}</div>
    </div>
  );
}
