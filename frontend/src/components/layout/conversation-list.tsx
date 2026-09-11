// frontend/src/components/layout/conversation-list.tsx
'use client';

import { useEffect, useState } from 'react';
import { usePathname, useRouter } from 'next/navigation';
import { api } from '@/lib/api';
import type { ConversationSummary } from '@/types';
import { ConversationListItem } from './conversation-list-item';
import { deriveHasTrip, sortByUpdatedAtDesc } from '@/lib/conversations';
import { subscribeConversationsChanged } from '@/lib/conversations-store';

// conversation-list-ui：拉取全部会话、按更新时间倒序、空态轻量文案、点击进入会话视图。
// 列表不按状态筛选，全部会话常驻（对齐画布与决策）。
interface ConversationListProps {
  /** 通知父组件：当前会话是否为「初始新会话」（尚无消息），用于禁用「新建会话」 */
  onCurrentEmptyChange?: (empty: boolean) => void;
}

export function ConversationList({ onCurrentEmptyChange }: ConversationListProps) {
  const pathname = usePathname();
  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let cancelled = false;
    // 单次加载 + 订阅「会话列表变更」事件：新建会话（待发言模式 / ＋新建会话按钮）后
    // 由创建方调用 notifyConversationsChanged() 触发此处重拉，列表才会出现新会话，
    // 否则只会在整页刷新时刷新（此前的行为，已确认是 bug）。
    const load = () => {
      api.conversations
        .list()
        .then((list) => {
          if (!cancelled) setConversations(sortByUpdatedAtDesc(list));
        })
        .catch(() => {
          // 列表加载失败不阻断侧边栏其余部分
        })
        .finally(() => {
          if (!cancelled) setLoading(false);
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
  const currentId = pathname.startsWith('/conversations/')
    ? pathname.split('/')[2]
    : null;
  const currentConv = currentId
    ? conversations.find((c) => c.id === currentId)
    : undefined;
  // 初始新会话：当前正处于某会话视图，且该会话尚无首条用户消息
  // （后端 _derive_title 将标题回退为「新对话」）。此时再点「新建会话」无意义。
  const currentIsEmptyNew = !!currentConv && currentConv.title === '新对话';

  useEffect(() => {
    onCurrentEmptyChange?.(currentIsEmptyNew);
  }, [currentIsEmptyNew, onCurrentEmptyChange]);

  // conversation-item-actions：本地即时反映重命名/删除，删除当前会话时跳离已删视图。
  function handleRenamed(id: string, title: string) {
    setConversations((prev) => prev.map((c) => (c.id === id ? { ...c, title } : c)));
  }

  function handleDeleted(id: string) {
    setConversations((prev) => prev.filter((c) => c.id !== id));
    if (id === currentId) {
      router.push('/');
    }
  }

  if (!loading && conversations.length === 0) {
    return (
      <p className="px-3 py-4 font-sans text-[14px] text-muted-foreground">
        还没有会话，点击「新建会话」开始规划
      </p>
    );
  }

  return (
    // h-full 约束在父级 flex-1 的剩余高度内，溢出时由本容器滚动，
    // 避免长列表撑开侧边栏、挤掉底部用户区。
    <nav className="flex h-full flex-col gap-1 overflow-y-auto pr-1">
      {conversations.map((c) => (
        <ConversationListItem
          key={c.id}
          id={c.id}
          title={c.title}
          updatedAt={c.updated_at}
          selected={pathname === `/conversations/${c.id}`}
          hasTrip={deriveHasTrip(c)}
          onRenamed={handleRenamed}
          onDeleted={handleDeleted}
        />
      ))}
    </nav>
  );
}
