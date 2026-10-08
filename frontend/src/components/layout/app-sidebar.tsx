// frontend/src/components/layout/app-sidebar.tsx
'use client';

import { useCallback, useEffect, useState } from 'react';
import { usePathname, useRouter } from 'next/navigation';
import { useAuth } from '@/lib/auth-context';
import { SettingsMenu } from '@/components/layout/settings-menu';
import { ConversationList } from './conversation-list';

// app-sidebar-ui 4.x：常驻会话列表侧边栏。五段：
// 品牌区 / ＋ 新建会话 / 会话列表区 / 分隔线 / 用户区。
// 「规划中」「我的行程」两项导航已随 change app-sidebar-conversation-list 移除。
export function AppSidebar() {
  const { user } = useAuth();
  const router = useRouter();
  const pathname = usePathname();
  const [messageState, setMessageState] = useState<{ id: string | null; has: boolean | null }>({ id: null, has: null });
  const [switchingFromPath, setSwitchingFromPath] = useState<string | null>(null);

  const switching = switchingFromPath === pathname;
  const inConversation = pathname.startsWith('/conversations/');
  const currentId = inConversation ? pathname.split('/')[2] : null;
  const newDisabled = switching || pathname === '/' || (inConversation && (messageState.id !== currentId || messageState.has !== true));
  const onCurrentMessageStateChange = useCallback((id: string | null, has: boolean | null) => {
    setMessageState({ id, has });
  }, []);

  useEffect(() => {
    if (switchingFromPath && pathname !== switchingFromPath) {
      window.setTimeout(() => setSwitchingFromPath(null), 0);
    }
  }, [pathname, switchingFromPath]);

  // 显示名缺失时回退邮箱
  const displayName = user?.display_name || user?.email || '';
  const initial = displayName.charAt(0);

  const handleNewConversation = () => {
    if (newDisabled) return;
    setSwitchingFromPath(pathname);
    router.push('/');
  };

  return (
    <aside className="sticky top-0 flex h-screen w-[240px] shrink-0 flex-col bg-white px-4 py-6">
      {/* 品牌区：Logo 标记 28×28 r8 主色 + 产品名 Inter Bold 18 */}
      <div className="flex items-center gap-3">
        <div className="h-7 w-7 rounded-lg bg-primary" />
        <span className="font-sans text-[18px] font-bold text-primary">Tripilot</span>
      </div>

      {/* ＋ 新建会话：208×40、圆角 10、主色填充、白字 */}
      <button
        type="button"
        onClick={handleNewConversation}
        disabled={newDisabled}
        className="mt-5 flex h-10 w-[208px] items-center justify-center rounded-[10px] bg-primary font-sans text-[14px] font-medium text-white disabled:cursor-not-allowed disabled:bg-muted disabled:text-muted-foreground"
      >
        ＋ 新建会话
      </button>

      {/* 会话列表区：可滚动，填充剩余空间 */}
      <div className="mt-4 min-h-0 flex-1">
        <ConversationList onCurrentMessageStateChange={onCurrentMessageStateChange} />
      </div>

      {/* 分隔线：1px #E2E8F0，位于列表区与用户区之间 */}
      <div className="my-3 h-px w-full bg-[#E2E8F0]" />

      {/* 用户区：头像 36×36 r18 + 首字 Bold 14 主色，用户名 Regular 14 文本主色，设置图标右对齐 */}
      <div className="flex items-center gap-3">
        <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-primary-soft font-sans text-[14px] font-bold text-primary">
          {initial}
        </div>
        <span className="truncate font-sans text-[14px] font-normal text-foreground">
          {displayName}
        </span>
        <SettingsMenu />
      </div>
    </aside>
  );
}
