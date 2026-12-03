// frontend/src/components/layout/conversation-list.tsx
'use client';

import { useEffect, useRef, useState } from 'react';
import { usePathname, useRouter } from 'next/navigation';
import { api } from '@/lib/api';
import type { ConversationSummary } from '@/types';
import { ConversationListItem } from './conversation-list-item';
import { deriveHasTrip, sortByUpdatedAtDesc } from '@/lib/conversations';
import { subscribeConversationsChanged } from '@/lib/conversations-store';

// conversation-list-ui：拉取全部摘要供状态判断，只展示有用户消息的会话。
interface ConversationListProps {
  emptyMessage?: string;
  onCurrentMessageStateChange?: (id: string | null, hasUserMessage: boolean | null) => void;
  onNavigate?: () => void;
}

export function ConversationList({ emptyMessage = '还没有会话，点击「新建会话」开始规划', onCurrentMessageStateChange, onNavigate }: ConversationListProps) {
  const pathname = usePathname();
  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const requestSeq = useRef(0);

  useEffect(() => {
    let cancelled = false;
    // 单次加载 + 订阅消息提交后的列表变更事件。
    const load = () => {
      const seq = ++requestSeq.current;
      api.conversations
        .list()
        .then((list) => {
          if (!cancelled && seq === requestSeq.current) setConversations(sortByUpdatedAtDesc(list));
        })
        .catch(() => {
          // 列表加载失败不阻断侧边栏其余部分
        })
        .finally(() => {
          if (!cancelled && seq === requestSeq.current) setLoading(false);
        });
    };
    load();
    const unsubscribe = subscribeConversationsChanged(load);
    return () => {
      cancelled = true;
      unsubscribe();
    };
  }, []);

  const router = useRouter();
  const currentId = pathname.startsWith('/conversations/') ? pathname.split('/')[2] : null;
  const currentConv = currentId ? conversations.find((c) => c.id === currentId) : undefined;

  useEffect(() => {
    if (!currentId) {
      onCurrentMessageStateChange?.(null, false);
      return;
    }
    if (currentConv) {
      onCurrentMessageStateChange?.(currentId, currentConv.has_user_message);
      return;
    }
    onCurrentMessageStateChange?.(currentId, null);
    if (loading) return;
    let cancelled = false;
    api.conversations.get(currentId).then((detail) => {
      if (!cancelled) {
        onCurrentMessageStateChange?.(currentId, detail.messages.some((m) => m.role === 'user'));
      }
    }).catch(() => {});
    return () => { cancelled = true; };
  }, [currentId, currentConv, loading, onCurrentMessageStateChange]);

  const visibleConversations = conversations.filter((c) => c.has_user_message);

  // conversation-item-actions：本地即时反映重命名/删除，删除当前会话时跳离已删视图。
  function handleRenamed(id: string, title: string) {
    setConversations((prev) => prev.map((c) => (c.id === id ? { ...c, title } : c)));
  }

  function handleDeleted(id: string) {
    setConversations((prev) => prev.filter((c) => c.id !== id));
    if (id === currentId) {
      router.push('/');
      onNavigate?.();
    }
  }

  if (!loading && visibleConversations.length === 0) {
    return (
      <p className="px-3 py-4 font-sans text-[14px] text-muted-foreground">
        {emptyMessage}
      </p>
    );
  }

  return (
    // h-full 约束在父级 flex-1 的剩余高度内，溢出时由本容器滚动，
    // 避免长列表撑开侧边栏、挤掉底部用户区。
    <nav className="flex h-full flex-col gap-1 overflow-y-auto pr-1">
      {visibleConversations.map((c) => (
        <ConversationListItem
          key={c.id}
          id={c.id}
          title={c.title}
          updatedAt={c.updated_at}
          selected={pathname === `/conversations/${c.id}`}
          hasTrip={deriveHasTrip(c)}
          onRenamed={handleRenamed}
          onDeleted={handleDeleted}
          onNavigate={onNavigate}
        />
      ))}
    </nav>
  );
}
