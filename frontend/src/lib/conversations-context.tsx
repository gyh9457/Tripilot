// frontend/src/lib/conversations-context.tsx
'use client';

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useState,
} from 'react';
import { api } from '@/lib/api';
import { ConversationSummary } from '@/types';
import { useAuth } from '@/lib/auth-context';

interface ConversationsState {
  conversations: ConversationSummary[];
  isLoading: boolean;
  refresh: () => Promise<void>;
}

const ConversationsContext = createContext<ConversationsState | null>(null);

export function ConversationsProvider({ children }: { children: React.ReactNode }) {
  const { user } = useAuth();
  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [isLoading, setIsLoading] = useState(false);

  const refresh = useCallback(async () => {
    // design D5：未登录时保持空列表且不发请求（与现有 AuthGuard 同信号源）。
    if (!user) {
      setConversations([]);
      return;
    }
    setIsLoading(true);
    try {
      setConversations(await api.conversations.list());
    } catch {
      // 列表加载失败不阻断页面：侧边栏回退为空态
      setConversations([]);
    } finally {
      setIsLoading(false);
    }
  }, [user]);

  useEffect(() => {
    if (user) {
      void refresh();
    } else {
      setConversations([]);
    }
  }, [user, refresh]);

  return (
    <ConversationsContext.Provider value={{ conversations, isLoading, refresh }}>
      {children}
    </ConversationsContext.Provider>
  );
}

export function useConversations(): ConversationsState {
  const ctx = useContext(ConversationsContext);
  if (!ctx) {
    throw new Error('useConversations must be used within ConversationsProvider');
  }
  return ctx;
}
