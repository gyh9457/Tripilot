// frontend/src/components/layout/app-shell.tsx
'use client';

import { useAuth } from '@/lib/auth-context';
import { ConversationSidebar } from '@/components/layout/conversation-sidebar';

// design D4：侧边栏挂根布局，但仅已登录时渲染；未登录只渲染内容区（登录/注册页形态不变）。
export function AppShell({ children }: { children: React.ReactNode }) {
  const { user, isLoading } = useAuth();

  if (isLoading || !user) {
    return <>{children}</>;
  }

  return (
    <div className="flex min-h-screen">
      <ConversationSidebar />
      <div className="flex-1 overflow-y-auto">{children}</div>
    </div>
  );
}
