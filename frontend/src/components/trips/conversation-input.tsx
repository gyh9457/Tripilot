'use client';

import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  AssistantRuntimeProvider,
  ThreadPrimitive,
  useLocalRuntime,
  type ThreadMessageLike,
} from '@assistant-ui/react';
import { Thread } from '@/components/assistant-ui/elements/thread.aui';
import { ConversationDetail } from '@/components/conversations/conversation-detail';
import { ConversationHeader } from '@/components/trips/conversation-header';
import { GenerationProgressCard } from '@/components/trips/generation-progress-card';
import { PlanDaySection } from '@/components/trips/plan-day-section';
import { FailureAwareAssistantMessage } from '@/components/trips/failure-aware-assistant-message';
import { Skeleton } from '@/components/ui/skeleton';
import { api, streamTripStatus } from '@/lib/api';
import { notifyConversationsChanged } from '@/lib/conversations-store';
import {
  ApiError,
  ConversationMessage,
  CreateTripRequest,
  Day,
  ParsedRequirement,
  Trip,
} from '@/types';
import { createRequirementAdapter } from '@/lib/assistant/requirement-adapter';
import {
  deriveConversationTitle,
  deriveFlowState,
  diffHighlightedItemIds,
  tripDayCount,
  type FlowState,
} from '@/lib/assistant/flow-state';

/** 空态目的地快捷入口（D4）：点击即以示例提示词直接发起对话，不填入输入框等待二次确认。 */
const DESTINATION_SUGGESTIONS = [
  { text: '东京', prompt: '去东京玩 5 天' },
  { text: '京都', prompt: '去京都玩 4 天' },
  { text: '大阪', prompt: '去大阪玩 3 天' },
  { text: '北海道', prompt: '去北海道玩 6 天' },
];

const COMPOSER_PLACEHOLDER: Record<FlowState, string> = {
  empty: '说说你想去哪，比如「东京 5 天」',
  clarifying: '说说你的想法，或让我继续优化…',
  generating: '正在生成中，请稍候…',
  failed: '说说你的想法，或让我继续优化…',
  generated: '说说你的想法，或让我继续优化…',
};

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
   * 只读模式：仅呈现关联行程，不提供输入入口。
   * 需配合 conversationId 使用；缺失时不渲染。
   */
  readOnly?: boolean;
}

/**
 * 对话视图统一入口（D2 合一）：
 * - 传 conversationId → 续聊；不传 → 新建。
 * - readOnly → 只读行程视图，不挂载 assistant-ui runtime。
 * 只读分支提前返回，本组件自身不含 hook，避免模式切换导致 hook 数量变化。
 */
export function ConversationInput({ conversationId, readOnly = false }: ConversationInputProps) {
  if (readOnly) {
    return conversationId ? <ConversationDetail id={conversationId} /> : null;
  }
  return <ConversationSession conversationId={conversationId} />;
}

/** 从初始消息中萃取首条用户消息文本，作为「有对话但未生成行程」时的会话标题（与侧边栏同源）。 */
function firstUserMessageText(messages: ThreadMessageLike[]): string | undefined {
  const msg = messages.find((m) => m.role === 'user');
  const content = msg?.content;
  if (!content) return undefined;
  if (typeof content === 'string') return content;
  if (Array.isArray(content)) {
    return content
      .map((part) => {
        if (typeof part === 'string') return part;
        if (part && typeof part === 'object' && 'text' in part) {
          return (part as { text?: unknown }).text;
        }
        return '';
      })
      .filter((t): t is string => typeof t === 'string')
      .join('');
  }
  return undefined;
}

function ConversationWelcome() {
  return (
    <div className="aui-thread-welcome-root mb-6 flex flex-col items-center px-4 text-center">
      <div className="flex h-16 w-16 items-center justify-center rounded-full bg-primary-soft text-2xl font-bold text-primary">
        T
      </div>
      <h1 className="mt-6 text-[28px] font-bold leading-tight text-foreground">
        今天想去哪儿？
      </h1>
      <p className="mt-2 text-[15px] text-muted-foreground">
        告诉我目的地、天数、偏好，我来帮你规划行程
      </p>
      <div className="mt-6 flex flex-wrap items-center justify-center gap-2">
        {DESTINATION_SUGGESTIONS.map((suggestion) => (
          <ThreadPrimitive.Suggestion
            key={suggestion.text}
            prompt={suggestion.prompt}
            send
            className="aui-thread-welcome-suggestion inline-flex h-8 items-center rounded-2xl border border-border bg-secondary px-3 text-sm text-foreground transition-colors hover:border-primary hover:text-primary"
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

function hasFailureMessage(messages: ConversationMessage[]): boolean {
  return messages.some((m) => m.type === 'GENERATION_FAILED');
}

/** 当前订阅中的生成任务（D5）：id + 递增 token，token 变化用于重跑时重建订阅。 */
interface ActiveGeneration {
  tripId: string;
  token: number;
}

/**
 * 续聊模式需先取回历史再建 runtime（initialMessages 只在运行时创建时读取），
 * 故此处先 loading，加载完成后挂载会话组件。同时取回关联行程，
 * 使重新进入会话也能按行程状态恢复呈现（D2/4.7）。
 */
function ConversationSession({ conversationId }: { conversationId?: string }) {
  const [history, setHistory] = useState<ThreadMessageLike[] | null>(
    conversationId ? null : [],
  );
  const [initialTrip, setInitialTrip] = useState<Trip | null>(null);
  const [initialFailure, setInitialFailure] = useState(false);
  const [historyError, setHistoryError] = useState('');

  useEffect(() => {
    if (!conversationId) return;
    let cancelled = false;
    setHistoryError('');
    api.conversations
      .get(conversationId)
      .then(async (detail) => {
        if (cancelled) return;
        // 先取回关联行程再 setHistory：ConversationThread 以 initialTrip 作为
        // useState 初值，若行程晚于挂载到达，trip/generatedPlan 会永久停在 null，
        // 「查看行程」入口与行程方案都不会呈现。
        let trip: Trip | null = null;
        if (detail.trip_id) {
          try {
            trip = await api.trips.get(detail.trip_id);
          } catch {
            // 行程取回失败：退回澄清态，不阻断对话
          }
        }
        if (cancelled) return;
        setHistory(toThreadMessages(detail.messages));
        setInitialFailure(hasFailureMessage(detail.messages));
        setInitialTrip(trip);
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
      initialTrip={initialTrip}
      initialFailure={initialFailure}
    />
  );
}

function ConversationThread({
  conversationId,
  initialMessages,
  initialTrip,
  initialFailure,
}: {
  conversationId?: string;
  initialMessages: ThreadMessageLike[];
  initialTrip: Trip | null;
  initialFailure: boolean;
}) {
  const [parsed, setParsed] = useState<ParsedRequirement | null>(null);
  const [parseError, setParseError] = useState<string | null>(null);
  const [offTopicNotice, setOffTopicNotice] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  // 生成任务：创建或重试后置位，驱动状态流订阅（G1/D5）
  const [activeGeneration, setActiveGeneration] = useState<ActiveGeneration | null>(null);
  const [trip, setTrip] = useState<Trip | null>(initialTrip);
  const [generatedPlan, setGeneratedPlan] = useState<Trip | null>(
    initialTrip?.status === 'GENERATED' ? initialTrip : null,
  );
  const [hasFailure, setHasFailure] = useState(initialFailure);
  const [hasMessages, setHasMessages] = useState(initialMessages.length > 0);
  // 上一版方案快照（D6）：仅在本会话内触发生成时记录，用于微调回显的高亮比对。
  const previousDaysRef = useRef<Day[] | null>(null);
  const runTokenRef = useRef(0);
  // 连续离题轮次,用 ref 以便适配器在同一次 run 内同步读取(状态更新在该 tick 不可见)
  const offTopicStreakRef = useRef(0);
  // 累积需求的最新值,用 ref 供适配器透传历史(异步生成器闭包捕获的是旧 state)
  const parsedRef = useRef<ParsedRequirement | null>(null);
  // 当前会话 id:续聊模式下由路由锁定;新建模式下挂载时复用或创建(D2/D7)
  const conversationIdRef = useRef<string | null>(conversationId ?? null);
  // 防止 React 18 StrictMode 下 effect 双调用导致重复建会话
  const didInitRef = useRef(false);
  // 会话在后端已不存在(append 收到 404,如被软删 / 库被重置):置位后停写并提示用户。
  const [conversationGone, setConversationGone] = useState(false);

  const flowState = deriveFlowState({
    hasMessages,
    trip,
    hasFailure,
    generating: activeGeneration !== null,
    hasPlan: generatedPlan !== null,
  });

  const highlightedIds = useMemo(
    () => diffHighlightedItemIds(previousDaysRef.current, generatedPlan?.days ?? []),
    [generatedPlan],
  );
  // 微调回显：存在上一版快照说明本轮是在已有方案上的修改
  const isRefinement = previousDaysRef.current !== null;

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
      // 复用前先校验：会话可能已被软删 / 库被重置 / 切换账号，旧 id 失效会致后续写入全部 404。
      // 任何取回失败都回落到新建，避免长期持有死 id（参见后端 append_message 的 owner+未删过滤）。
      if (id) {
        try {
          await api.conversations.get(id);
        } catch {
          id = null;
        }
      }
      if (!id) {
        try {
          const conv = await api.conversations.create();
          id = conv.id;
        } catch {
          id = null;
        }
      }
      if (id) {
        sessionStorage.setItem(PENDING_CONVERSATION_KEY, id);
        // 新建后通知侧边栏重拉列表，否则新会话不会出现在会话列表中（conversation-list.tsx 只在挂载时拉一次）。
        notifyConversationsChanged();
      }
      conversationIdRef.current = id;
    })();
  }, [conversationId]);

  /**
   * 重新进入会话时按行程状态恢复呈现（D2/4.7）：
   * 行程仍为 PLANNING 且尚无失败消息 → 续订状态流，不呈现空白。
   */
  useEffect(() => {
    if (!initialTrip || initialTrip.status !== 'PLANNING' || initialFailure) return;
    runTokenRef.current += 1;
    setActiveGeneration({ tripId: initialTrip.id, token: runTokenRef.current });
  }, [initialTrip, initialFailure]);

  /** 回查会话是否已写入失败消息，用于订阅中断时退出生成态（D8）。 */
  const refreshFailureState = useCallback(async () => {
    const currentConversationId = conversationIdRef.current;
    if (!currentConversationId) return;
    try {
      const detail = await api.conversations.get(currentConversationId);
      if (hasFailureMessage(detail.messages)) {
        setHasFailure(true);
        setActiveGeneration(null);
      }
    } catch {
      // 回查失败不阻断对话
    }
  }, []);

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
        if (event.failed) {
          // 生成失败（含任务被取消/超时）：退出生成态并回查失败消息，
          // 切到 failed 态（而非永远等待 GENERATED）。SSE 仅推状态，
          // 失败详情以会话内 GENERATION_FAILED 消息呈现（D8）。
          controller.abort();
          void refreshFailureState();
          return;
        }
        if (event.status !== 'GENERATED') return;
        // 终态：停止订阅并取回方案（SSE 仅推状态，不携带 days）
        controller.abort();
        api.trips
          .get(tripId)
          .then((nextTrip) => {
            setTrip(nextTrip);
            setGeneratedPlan(nextTrip);
          })
          .catch(() => setParseError('行程已生成，但加载详情失败，请刷新重试。'));
      },
      controller.signal,
    ).catch(() => {
      // 订阅失败/中断：回查会话，判断是否已写入失败消息并退出生成态
      void refreshFailureState();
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
        const created = await api.trips.create(payload);
        // 不跳离会话（G1）：进度与方案内联呈现。
        runTokenRef.current += 1;
        // 记录上一版方案用于微调比对（D6）：首次生成时无上一版
        previousDaysRef.current = generatedPlan?.days ?? null;
        setGeneratedPlan(null);
        setHasFailure(false);
        setParseError(null);
        setTrip({ ...created, status: 'PLANNING' });
        setActiveGeneration({ tripId: created.id, token: runTokenRef.current });
        sessionStorage.removeItem(PENDING_CONVERSATION_KEY);
        return { id: created.id };
      } catch (err) {
        setParseError(err instanceof ApiError ? err.message : '生成失败，请重试');
        return null;
      } finally {
        setSubmitting(false);
      }
    },
    [generatedPlan],
  );

  const adapter = useMemo(
    () =>
      createRequirementAdapter({
        onParsed: (next) => {
          setHasMessages(true);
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
          setHasMessages(true);
          offTopicStreakRef.current = 0;
          setOffTopicNotice(null);
          setParsed(null);
          parsedRef.current = null;
          setParseError('没能理解这段需求，换种说法试试。');
        },
        getOffTopicStreak: () => offTopicStreakRef.current,
        getHistory: () => parsedRef.current,
        getConversationId: () => conversationIdRef.current,
        // append 收到 404:会话在后端已不存在。先清死 id,再异步重建一个新会话,
        // 回填 ref 与 pending 缓存,使后续写入(含本轮重试)透明落到新会话,用户无感知。
        // 重建失败才置 conversationGone 提示用户刷新。
        onConversationLost: async () => {
          conversationIdRef.current = null;
          try {
            sessionStorage.removeItem(PENDING_CONVERSATION_KEY);
          } catch {
            // sessionStorage 不可用时忽略,不影响主流程
          }
          try {
            const conv = await api.conversations.create();
            conversationIdRef.current = conv.id;
            try {
              sessionStorage.setItem(PENDING_CONVERSATION_KEY, conv.id);
            } catch {
              // sessionStorage 不可用时忽略
            }
            notifyConversationsChanged();
            setConversationGone(false);
          } catch {
            // 重建失败:保留失效提示,等用户刷新
            setConversationGone(true);
          }
        },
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

  const title = deriveConversationTitle(trip, firstUserMessageText(initialMessages));
  const dayCount = generatedPlan ? tripDayCount(generatedPlan) : 0;

  // 内联方案（页 5）：作为 afterMessages 插槽渲染进 Thread 的 Viewport 滚动容器内，
  // 与消息同一滚动流。不得放回 Thread 外的兄弟节点——外层是定高 flex 列，
  // 方案无高度约束时会把 min-h-0 的消息视口挤压到 0（表现为只剩方案、看不到消息）。
  const planSection = generatedPlan ? (
    <div className="flex flex-col gap-6 pb-6">
      {isRefinement && (
        <p className="text-center text-[13px] text-muted-foreground">
          ··· 以上为之前的对话 ···
        </p>
      )}
      <p className="text-[15px] font-medium text-foreground">
        好的，{generatedPlan.destination.city}
        {dayCount > 0 ? ` ${dayCount} 日` : ''}行程已经生成好了：
      </p>
      {generatedPlan.days.map((day) => (
        <PlanDaySection
          key={day.id}
          day={day}
          highlightIds={isRefinement ? highlightedIds : undefined}
        />
      ))}
      {isRefinement && (
        <p className="text-xs text-muted-foreground">
          已按你的要求更新安排，新增与调整的条目已标注。
        </p>
      )}
    </div>
  ) : null;

  return (
    <AssistantRuntimeProvider runtime={runtime}>
      <div className="flex h-full min-h-0 flex-col">
        {flowState !== 'empty' && (
          <ConversationHeader
            title={title}
            state={flowState}
            conversationId={conversationId ?? conversationIdRef.current}
          />
        )}

        {/* 会话区可滚动，composer 由 Thread 固定在 Viewport 下方常驻（D9） */}
        <div className="relative min-h-0 flex-1">
          <div className="h-full">
            <Thread
              components={{
                Welcome: ConversationWelcome,
                AssistantMessage: () => <FailureAwareAssistantMessage onRetry={retry} />,
                composerPlaceholder: COMPOSER_PLACEHOLDER[flowState],
                composerDisabled: flowState === 'generating',
                afterMessages: planSection,
              }}
            />
          </div>
        </div>

        {parseError && (
          <div className="mx-auto w-full max-w-2xl rounded-md border border-dashed p-4 text-sm text-muted-foreground">
            <p>{parseError}</p>
            <p className="mt-1">你可以修改上方的描述重新发送。</p>
          </div>
        )}

        {offTopicNotice && (
          <div className="mx-auto w-full max-w-2xl rounded-md border border-dashed p-4 text-sm text-muted-foreground">
            <p>{offTopicNotice}</p>
            <p className="mt-1">你可以换种方式描述你的旅行想法。</p>
          </div>
        )}

        {conversationGone && (
          <div className="mx-auto w-full max-w-2xl rounded-md border border-dashed border-destructive/40 p-4 text-sm text-destructive">
            <p>该会话已在服务端不存在（可能已被删除或服务端数据已重置）。</p>
            <p className="mt-1">本次对话不再写入历史，刷新页面即可重新开始一段新会话。</p>
          </div>
        )}

        {/* 生成进度（页 4）：内容高度有限，留在滚动容器外不影响消息视口 */}
        {flowState === 'generating' && (
          <div className="mx-auto w-full max-w-2xl pb-6">
            <GenerationProgressCard
              destination={trip?.destination?.city}
              dayCount={trip ? tripDayCount(trip) : undefined}
              createdAt={trip?.created_at}
            />
          </div>
        )}
      </div>
    </AssistantRuntimeProvider>
  );
}
