// frontend/src/components/layout/app-shell.tsx
'use client';

import { useAuth } from '@/lib/auth-context';
import { ConversationSidebar } from '@/components/layout/conversation-sidebar';

// design D4：侧边栏挂根布局，但仅已登录时渲染；未登录只渲染内容区（登录/注册页形态不变）。
// ui-trips-list D2：扩展可选 sidebar 槽，默认 ConversationSidebar（对话路由零改动）；
// 行程页以 sidebar={null} 进入同一外壳框架，待应用主导航侧边栏 change 填充。
export function AppShell({
  children,
  sidebar = <ConversationSidebar />,
}: {
  children: React.ReactNode;
  sidebar?: React.ReactNode;
}) {
  const { user, isLoading } = useAuth();

  if (isLoading || !user) {
    return <>{children}</>;
  }

  return (
    <div className="flex min-h-screen">
      {sidebar}
      <div className="flex-1 overflow-y-auto">{children}</div>
    </div>
  );
}
