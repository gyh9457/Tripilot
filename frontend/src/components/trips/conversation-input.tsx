'use client';

import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import Link from 'next/link';
import {
  AssistantRuntimeProvider,
  ThreadPrimitive,
  useLocalRuntime,
  type ThreadMessageLike,
} from '@assistant-ui/react';
import { Thread } from '@/components/assistant-ui/elements/thread.aui';
import { ConversationDetail } from '@/components/conversations/conversation-detail';
import { DayTimeline } from '@/components/trips/day-timeline';
import { FailureAwareAssistantMessage } from '@/components/trips/failure-aware-assistant-message';
import { Skeleton } from '@/components/ui/skeleton';
import { Button } from '@/components/ui/button';
import { api, streamTripStatus } from '@/lib/api';
import {
  ApiError,
  ConversationMessage,
  CreateTripRequest,
  ParsedRequirement,
  Trip,
} from '@/types';
import { createRequirementAdapter } from '@/lib/assistant/requirement-adapter';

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

/** 当前订阅中的生成任务（D5）：id + 递增 token，token 变化用于重跑时重建订阅。 */
interface ActiveGeneration {
  tripId: string;
  token: number;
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
        <div className="py-24">
          <div className="space-y-4">
            <Skeleton className="h-16 w-3/4" />
            <Skeleton className="ml-auto h-16 w-2/3" />
            <Skeleton className="h-16 w-11/12" />
          </div>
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
  const [parsed, setParsed] = useState<ParsedRequirement | null>(null);
  const [parseError, setParseError] = useState<string | null>(null);
  const [offTopicNotice, setOffTopicNotice] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  // 生成任务：创建或重试后置位，驱动状态流订阅（G1/D5）
  const [activeGeneration, setActiveGeneration] = useState<ActiveGeneration | null>(null);
  const [generatedPlan, setGeneratedPlan] = useState<Trip | null>(null);
  const runTokenRef = useRef(0);
  // 连续离题轮次,用 ref 以便适配器在同一次 run 内同步读取(状态更新在该 tick 不可见)
  const offTopicStreakRef = useRef(0);
  // 累积需求的最新值,用 ref 供适配器透传历史(异步生成器闭包捕获的是旧 state)
  const parsedRef = useRef<ParsedRequirement | null>(null);
  // 当前会话 id:续聊模式下由路由锁定;新建模式下挂载时复用或创建(D2/D7)
  const conversationIdRef = useRef<string | null>(conversationId ?? null);
  // 防止 React 18 StrictMode 下 effect 双调用导致重复建会话
  const didInitRef = useRef(false);
  // T9（D7）：微调闭环入口聚焦会话输入框，复用既有规划编排（解析→确认→重新生成）。
  const containerRef = useRef<HTMLDivElement>(null);
  const focusComposer = useCallback(() => {
    const el = containerRef.current?.querySelector('textarea');
    if (el instanceof HTMLTextAreaElement) el.focus();
  }, []);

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
    })();
  }, [conversationId]);

  /**
   * 生成中订阅该 trip 的状态流（D5）：终态 GENERATED 时停订并拉取全量方案内联呈现，
   * 不跳转离开会话（G1）。组件卸载或重跑（token 变化）时清理订阅。
   */
  useEffect(() => {
    if (!activeGeneration) return;
    const { tripId } = activeGeneration;
    const controller = new AbortController();

    streamTripStatus(
      tripId,
      (event) => {
        if (event.status !== 'GENERATED') return;
        // 终态：停止订阅并取回方案（SSE 仅推状态，不携带 days）
        controller.abort();
        api.trips
          .get(tripId)
          .then((trip) => setGeneratedPlan(trip))
          .catch(() => setParseError('行程已生成，但加载详情失败，请刷新重试。'));
      },
      controller.signal,
    ).catch(() => {
      // 订阅失败/中断不阻断对话：详情链接仍可跳转
    });

    return () => {
      controller.abort();
    };
  }, [activeGeneration]);

  /**
   * 触发行程生成（创建 or 重试，依赖后端 upsert）。
   * 持有会话 id（续聊模式由路由锁定，新建模式由 init effect 建立）。
   */
  const triggerGeneration = useCallback(
    async (requirement: ParsedRequirement) => {
      const destination = requirement.destination;
      const dateRange = requirement.date_range;
      if (!destination || !dateRange) return null;
      const currentConversationId = conversationIdRef.current;
      if (!currentConversationId) {
        setParseError('会话尚未就绪，请稍后重试。');
        return null;
      }
      const payload: CreateTripRequest = {
        destination,
        date_range: dateRange,
        preferences: requirement.preferences,
        conversation_id: currentConversationId,
      };
      setSubmitting(true);
      try {
        const trip = await api.trips.create(payload);
        // 不跳离会话（G1）：进度与方案内联呈现。
        runTokenRef.current += 1;
        setGeneratedPlan(null);
        setParseError(null);
        setActiveGeneration({ tripId: trip.id, token: runTokenRef.current });
        sessionStorage.removeItem(PENDING_CONVERSATION_KEY);
        return { id: trip.id };
      } catch (err) {
        setParseError(err instanceof ApiError ? err.message : '生成失败，请重试');
        return null;
      } finally {
        setSubmitting(false);
      }
    },
    [],
  );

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
        onConfirmRequested: (next) => triggerGeneration(next),
      }),
    [triggerGeneration],
  );

  // 行内重试：用当前已解析需求重新走 upsert（D1 + D4）。无解析时禁用。
  const retryingRef = useRef(false);
  const retry = useCallback(async () => {
    if (!parsedRef.current || retryingRef.current) return;
    retryingRef.current = true;
    try {
      await triggerGeneration(parsedRef.current);
    } finally {
      retryingRef.current = false;
    }
  }, [triggerGeneration]);

  const runtime = useLocalRuntime(adapter, { initialMessages });

  return (
    <AssistantRuntimeProvider runtime={runtime}>
      <div ref={containerRef} className="mx-auto flex w-full max-w-2xl flex-col gap-4">
        {conversationId && (
          <div className="flex items-center gap-2 rounded-lg border bg-muted/40 px-3 py-2 text-sm">
            <span className="text-muted-foreground">想调整行程？</span>
            <Button
              type="button"
              variant="outline"
              size="sm"
              className="rounded-btn"
              onClick={focusComposer}
            >
              微调行程
            </Button>
            <span className="text-muted-foreground">描述你的修改，我会重新规划。</span>
          </div>
        )}
        <div className="h-[70vh] min-h-[420px]">
          <Thread
            components={{
              Welcome: ConversationWelcome,
              AssistantMessage: () => (
                <FailureAwareAssistantMessage onRetry={retry} />
              ),
            }}
          />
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

        {/* 生成进度（页 4）/ 内联方案（页 5）：留在会话内，不跳离（G1/D5） */}
        {activeGeneration && (
          <div className="flex flex-col gap-3 rounded-lg border p-4">
            {!generatedPlan ? (
              <div className="flex items-center gap-3 text-sm text-muted-foreground">
                <span className="h-4 w-4 animate-spin rounded-full border-2 border-muted border-t-primary" />
                正在生成你的行程，完成后会显示在这里…
              </div>
            ) : (
              <>
                <h3 className="font-medium">行程方案已生成</h3>
                <div className="space-y-6">
                  {generatedPlan.days.map((day) => (
                    <DayTimeline key={day.id} day={day} />
                  ))}
                </div>
                <Link
                  href={`/conversations/${generatedPlan.conversation_id}?readonly=1`}
                  className="text-sm text-primary hover:underline"
                >
                  查看完整行程 →
                </Link>
              </>
            )}
          </div>
        )}
      </div>
    </AssistantRuntimeProvider>
  );
}
