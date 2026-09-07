'use client';

import { useEffect, useMemo, useRef, useState } from 'react';
import { useRouter } from 'next/navigation';
import {
  AssistantRuntimeProvider,
  ThreadPrimitive,
  useLocalRuntime,
  type ThreadMessageLike,
} from '@assistant-ui/react';
import { Thread } from '@/components/assistant-ui/elements/thread.aui';
import { ConversationDetail } from '@/components/conversations/conversation-detail';
import { api } from '@/lib/api';
import {
  ApiError,
  ConversationMessage,
  CreateTripRequest,
  ParsedRequirement,
} from '@/types';
import { createRequirementAdapter } from '@/lib/assistant/requirement-adapter';
import { useConversations } from '@/lib/conversations-context';

const SCENARIO_SUGGESTIONS = [
  { text: '亲子出游', prompt: '带娃去上海玩两天，轻松一点，多去儿童友好景点' },
  { text: '蜜月旅行', prompt: '和伴侣去三亚度蜜月，浪漫安静，预算充足' },
  { text: '商务出差', prompt: '去北京出差三天，靠近国贸，高效紧凑' },
  { text: '背包穷游', prompt: '一个人背包去成都玩一周，预算经济，吃遍小吃' },
];

const OFF_TOPIC_SOFT_GUIDE = '我专注旅行规划。如果你要出行，告诉我目的地和日期，我来帮你规划。';
const OFF_TOPIC_BOUNDARY = '我是旅行规划助手，只处理与出行、行程相关的问题。需要我帮你规划一段行程吗？';

// 会话级存储中记录的"尚未发言"空会话 id(D2):刷新同一标签页仍有效,
// 创建行程后清除(该会话不再是空的)。换标签页/设备仍会新建,残留量可接受。
const PENDING_CONVERSATION_KEY = 'pending_conversation_id';

export interface ConversationInputProps {
  /**
   * 续聊模式：锁定该会话 id，加载历史并继续对话。
   * 不传 = 新建模式（自建/复用空会话）。
   */
  conversationId?: string;
  /**
   * 只读模式：仅回放历史，不提供输入入口（D6）。
   * 需配合 conversationId 使用；缺失时不渲染。
   */
  readOnly?: boolean;
}

/**
 * 对话视图统一入口（D2 合一）：
 * - 传 conversationId → 续聊；不传 → 新建。
 * - readOnly → 只读回放，不挂载 assistant-ui runtime。
 * 只读分支提前返回，本组件自身不含 hook，避免模式切换导致 hook 数量变化。
 */
export function ConversationInput({ conversationId, readOnly = false }: ConversationInputProps) {
  if (readOnly) {
    return conversationId ? <ConversationDetail id={conversationId} /> : null;
  }
  return <ConversationSession conversationId={conversationId} />;
}

function ConversationWelcome() {
  return (
    <div className="aui-thread-welcome-root mb-6 flex flex-col items-center px-4 text-center">
      <h1 className="aui-thread-welcome-message-inner fade-in slide-in-from-bottom-1 animate-in fill-mode-both text-2xl font-medium tracking-tight duration-200">
        告诉我你的旅行想法，我来帮你规划。
      </h1>
      <div className="mt-4 flex flex-wrap items-center justify-center gap-2">
        {SCENARIO_SUGGESTIONS.map((suggestion) => (
          <ThreadPrimitive.Suggestion
            key={suggestion.text}
            prompt={suggestion.prompt}
            send
            className="aui-thread-welcome-suggestion rounded-full border px-3 py-1.5 text-sm text-muted-foreground transition-colors hover:border-primary hover:text-foreground"
          >
            {suggestion.text}
          </ThreadPrimitive.Suggestion>
        ))}
      </div>
    </div>
  );
}

/** 服务端会话消息 → assistant-ui 初始消息（续聊时注入历史，D2）。 */
function toThreadMessages(messages: ConversationMessage[]): ThreadMessageLike[] {
  return messages.map((m) => ({
    role: m.role,
    content: [{ type: 'text' as const, text: m.content }],
    id: m.id,
    createdAt: m.created_at ? new Date(m.created_at) : undefined,
    // 语义类型透传到消息 metadata，供失败气泡渲染（D4）消费。
    metadata: { custom: { messageType: m.type ?? null } },
  }));
}

interface CreatedTrip {
  id: string;
  summary: string;
}

/**
 * 续聊模式需先取回历史再建 runtime（initialMessages 只在运行时创建时读取），
 * 故此处先 loading，加载完成后挂载会话组件。
 */
function ConversationSession({ conversationId }: { conversationId?: string }) {
  const [history, setHistory] = useState<ThreadMessageLike[] | null>(
    conversationId ? null : [],
  );
  const [historyError, setHistoryError] = useState('');

  useEffect(() => {
    if (!conversationId) return;
    let cancelled = false;
    setHistoryError('');
    api.conversations
      .get(conversationId)
      .then((detail) => {
        if (!cancelled) setHistory(toThreadMessages(detail.messages));
      })
      .catch(() => {
        if (!cancelled) setHistoryError('加载会话失败');
      });
    return () => {
      cancelled = true;
    };
  }, [conversationId]);

  if (conversationId) {
    if (historyError) {
      return (
        <div className="flex flex-col items-center justify-center py-24">
          <p className="text-muted-foreground">{historyError}</p>
        </div>
      );
    }
    if (history === null) {
      return (
        <div className="flex items-center justify-center py-24">
          <div className="h-8 w-8 animate-spin rounded-full border-4 border-muted border-t-primary" />
        </div>
      );
    }
  }

  // key 绑定会话，切换会话时重建 runtime 以重载 initialMessages。
  return (
    <ConversationThread
      key={conversationId ?? 'new'}
      conversationId={conversationId}
      initialMessages={history ?? []}
    />
  );
}

function ConversationThread({
  conversationId,
  initialMessages,
}: {
  conversationId?: string;
  initialMessages: ThreadMessageLike[];
}) {
  const router = useRouter();
  const { refresh } = useConversations();
  const [parsed, setParsed] = useState<ParsedRequirement | null>(null);
  const [parseError, setParseError] = useState<string | null>(null);
  const [offTopicNotice, setOffTopicNotice] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [createdTrip, setCreatedTrip] = useState<CreatedTrip | null>(null);
  // 连续离题轮次,用 ref 以便适配器在同一次 run 内同步读取(状态更新在该 tick 不可见)
  const offTopicStreakRef = useRef(0);
  // 累积需求的最新值,用 ref 供适配器透传历史(异步生成器闭包捕获的是旧 state)
  const parsedRef = useRef<ParsedRequirement | null>(null);
  // 当前会话 id:续聊模式下由路由锁定;新建模式下挂载时复用或创建(D2/D7)
  const conversationIdRef = useRef<string | null>(conversationId ?? null);
  // 防止 React 18 StrictMode 下 effect 双调用导致重复建会话
  const didInitRef = useRef(false);

  // 新建模式:挂载时复用空会话,不存在则创建并记入会话级存储(D2),随后刷新侧边栏。
  // 续聊模式:会话 id 已由路由锁定,无需也不得新建。
  useEffect(() => {
    if (conversationId) {
      conversationIdRef.current = conversationId;
      return;
    }
    if (didInitRef.current) return;
    didInitRef.current = true;
    (async () => {
      let id = sessionStorage.getItem(PENDING_CONVERSATION_KEY);
      if (!id) {
        try {
          const conv = await api.conversations.create();
          id = conv.id;
          sessionStorage.setItem(PENDING_CONVERSATION_KEY, id);
        } catch {
          id = null;
        }
      }
      conversationIdRef.current = id;
      refresh();
    })();
  }, [conversationId, refresh]);

  const adapter = useMemo(
    () =>
      createRequirementAdapter({
        onParsed: (next) => {
          setParseError(null);
          if (next.intent === 'off_topic') {
            offTopicStreakRef.current += 1;
            setOffTopicNotice(
              offTopicStreakRef.current >= 2 ? OFF_TOPIC_BOUNDARY : OFF_TOPIC_SOFT_GUIDE,
            );
          } else {
            offTopicStreakRef.current = 0;
            setOffTopicNotice(null);
          }
          parsedRef.current = next;
          setParsed(next);
        },
        onError: () => {
          offTopicStreakRef.current = 0;
          setOffTopicNotice(null);
          setParsed(null);
          parsedRef.current = null;
          setParseError('没能理解这段需求，换种说法试试。');
        },
        getOffTopicStreak: () => offTopicStreakRef.current,
        getHistory: () => parsedRef.current,
        getConversationId: () => conversationIdRef.current,
        onConfirmRequested: async (next) => {
          const destination = next.destination;
          const dateRange = next.date_range;
          if (!destination || !dateRange) return null;
          const currentConversationId = conversationIdRef.current;
          // conversation-native-ui D3：conversation_id 必填。会话尚未就绪时直接拦截，
          // 不发出请求（后端已改必填，缺字段会 400）。
          if (!currentConversationId) {
            setParseError('会话尚未就绪，请稍后重试。');
            return null;
          }
          const payload: CreateTripRequest = {
            destination,
            date_range: dateRange,
            preferences: next.preferences,
            conversation_id: currentConversationId,
          };
          setSubmitting(true);
          try {
            const trip = await api.trips.create(payload);
            setCreatedTrip({
              id: trip.id,
              summary: `${destination.city} · ${dateRange.start_date} 至 ${dateRange.end_date}`,
            });
            // 行程已建,该会话不再是空会话,清除标记(D2);并刷新侧边栏
            sessionStorage.removeItem(PENDING_CONVERSATION_KEY);
            refresh();
            return { id: trip.id };
          } catch (err) {
            setParseError(err instanceof ApiError ? err.message : '生成失败，请重试');
            return null;
          } finally {
            setSubmitting(false);
          }
        },
      }),
    [refresh],
  );

  const runtime = useLocalRuntime(adapter, { initialMessages });

  return (
    <AssistantRuntimeProvider runtime={runtime}>
      <div className="mx-auto flex w-full max-w-2xl flex-col gap-4">
        <div className="h-[70vh] min-h-[420px]">
          <Thread components={{ Welcome: ConversationWelcome }} />
        </div>

        {parseError && (
          <div className="rounded-md border border-dashed p-4 text-sm text-muted-foreground">
            <p>{parseError}</p>
            <p className="mt-1">你可以修改上方的描述重新发送。</p>
          </div>
        )}

        {offTopicNotice && (
          <div className="rounded-md border border-dashed p-4 text-sm text-muted-foreground">
            <p>{offTopicNotice}</p>
            <p className="mt-1">你可以换种方式描述你的旅行想法。</p>
          </div>
        )}

        {createdTrip && (
          <div className="flex flex-col gap-2 rounded-lg border p-4">
            <h3 className="font-medium">行程已生成</h3>
            <p className="text-sm text-muted-foreground">{createdTrip.summary}</p>
            <button
              type="button"
              onClick={() => router.push(`/trips/${createdTrip.id}`)}
              className="w-full rounded-md bg-primary py-2 text-sm font-medium text-primary-foreground"
            >
              查看完整行程
            </button>
          </div>
        )}
      </div>
    </AssistantRuntimeProvider>
  );
}
