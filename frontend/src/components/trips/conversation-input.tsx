'use client';

import { PublishedItinerary } from '@/components/trips/published-itinerary';
import { ItineraryRevisionDiff, revisionScopeLabel } from '@/components/trips/itinerary-revision-diff';
import { PlanningComposer } from '@/components/trips/planning-composer';
import { cancelOperation, cancellationPending, operationWasStopped, releaseExecution, waitForCancellation } from '@/lib/operation-cancellation';
import { accessErrorMessage } from '@/lib/access-errors';

import { memo, useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useRouter } from 'next/navigation';
import { Compass } from 'lucide-react';
import {
  AssistantRuntimeProvider,
  useLocalRuntime,
  type ChatModelAdapter,
  type ThreadMessageLike,
} from '@assistant-ui/react';
import { Thread } from '@/components/assistant-ui/elements/thread.aui';
import { ConversationDetail } from '@/components/conversations/conversation-detail';
import { ConversationHeader } from '@/components/trips/conversation-header';
import { PlanningActivityBlock } from '@/components/trips/planning-activity-block';
import { usePlanningActivities } from '@/hooks/use-planning-activities';
import { runIsActive, type PlanningRun } from '@/lib/planning-activity';
import { GenerationFailureBubble } from '@/components/trips/generation-failure-bubble';
import { PlanDaySection } from '@/components/trips/plan-day-section';
import { FailureAwareAssistantMessage } from '@/components/trips/failure-aware-assistant-message';
import { Skeleton } from '@/components/ui/skeleton';
import { api, streamTripStatus, type TripDraftEvent, type TripProgressEvent } from '@/lib/api';
import { onBrowserResume } from '@/lib/browser-resume';
import { acceptProgress } from '@/lib/generation-progress';
import { operationFailed, preserveOperationId, recoverOperation } from '@/lib/operation-recovery';
import { notifyConversationsChanged } from '@/lib/conversations-store';
import { ApiError, ConversationMessage, ConversationTurn, Day, Trip } from '@/types';
import { createRequirementAdapter } from '@/lib/assistant/requirement-adapter';
import {
  firstUserMessageText,
  persistedUtcDate,
  hasFailureMessage,
  toThreadMessages,
} from '@/lib/conversation-message-utils';
import {
  deriveConversationTitle,
  deriveFlowState,
  diffHighlightedItemIds,
  tripDayCount,
  type FlowState,
} from '@/lib/assistant/flow-state';

const StableThread = memo(Thread);

const COMPOSER_PLACEHOLDER: Record<FlowState, string> = {
  empty: '说说你想去哪，比如「成都 5 天」',
  clarifying: '说说你的想法，或让我继续优化…',
  generating: '说说你的想法，或让我继续优化…',
  failed: '说说你的想法，或让我继续优化…',
  generated: '说说你的想法，或让我继续优化…',
};

export interface ConversationInputProps {
  /**
   * 续聊模式：锁定该会话 id，加载历史并继续对话。
   * 不传 = 新建模式（首次发送时创建会话）。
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
  return <ConversationSession key={conversationId ?? 'new'} conversationId={conversationId} />;
}

function ConversationWelcome() {
  return (
    <div className="aui-thread-welcome-root mb-6 flex flex-col items-center px-4 text-center max-md:mb-5">
      <div className="grid size-12 place-items-center rounded-2xl border bg-card text-primary shadow-sm md:hidden">
        <Compass aria-hidden="true" className="size-6" strokeWidth={1.75} />
      </div>
      <div className="flex h-16 w-16 items-center justify-center rounded-full bg-primary-soft text-2xl font-bold text-primary max-md:hidden">
        T
      </div>
      <h1 className="mt-6 text-[28px] font-bold leading-tight text-foreground max-md:mt-4 max-md:text-[32px] max-md:tracking-tight">今天想去哪儿？</h1>
      <p className="mt-2 text-sm text-muted-foreground md:hidden">说说目的地、天数和旅行偏好</p>
      <p className="mt-2 text-[15px] text-muted-foreground max-md:hidden">
        告诉我你想去的国内城市、天数和偏好，我来帮你规划行程
      </p>

    </div>
  );
}

/** 当前订阅中的生成任务（D5）：id + 递增 token，token 变化用于重跑时重建订阅。 */
interface ActiveGeneration {
  tripId: string;
  runId?: string | null;
  token: number;
  recoverOnStart?: boolean;
}

/**
 * 续聊模式需先取回历史再建 runtime（initialMessages 只在运行时创建时读取），
 * 故此处先 loading，加载完成后挂载会话组件。同时取回关联行程，
 * 使重新进入会话也能按行程状态恢复呈现（D2/4.7）。
 */
function ConversationSession({ conversationId }: { conversationId?: string }) {
  const [history, setHistory] = useState<ThreadMessageLike[] | null>(conversationId ? null : []);
  const [initialOperationId, setInitialOperationId] = useState<string | null>(null);
  const [initialStopped, setInitialStopped] = useState(false);
  const [initialOperationActive, setInitialOperationActive] = useState(false);
  const [initialTrip, setInitialTrip] = useState<Trip | null>(null);
  const [initialFailure, setInitialFailure] = useState(false);
  const [initialFailureContent, setInitialFailureContent] = useState<string | null>(null);
  const [historyError, setHistoryError] = useState('');

  useEffect(() => {
    if (!conversationId) return;
    let cancelled = false;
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
        let failed = hasFailureMessage(detail.messages);
        let restoredOperationState: string | undefined;
        if (detail.active_operation_id || trip?.operation_id) {
          failed = false;
          try {
            const operation = await api.operations.get(detail.active_operation_id ?? trip!.operation_id!);
            if (cancelled) return;
            restoredOperationState = operation.state;
            failed = operationFailed(operation);
            if (failed && !hasFailureMessage(detail.messages)) setInitialFailureContent('原行程生成已失败或中断，请重试。');
          } catch {
            // Unknown current state stays in read-only generation recovery.
          }
        }
        const operationId = detail.active_operation_id ?? trip?.operation_id ?? null;
        setInitialOperationId(operationId);
        let stopped = Boolean(cancellationPending(conversationId));
        if (operationId) {
          stopped ||= operationWasStopped(conversationId, operationId)
            || ['cancel_requested', 'cancelled'].includes(restoredOperationState ?? '');
          if (restoredOperationState === 'cancel_requested') {
            void cancelOperation(conversationId, operationId).then(() => waitForCancellation(conversationId)).catch(() => {});
          }
        }
        if (stopped) {
          failed = false;
          setInitialFailureContent(null);
          void waitForCancellation(conversationId).catch(() => {});
        }
        setInitialOperationActive(Boolean(operationId) && !stopped && !['succeeded', 'failed', 'timed_out', 'interrupted', 'cancelled'].includes(restoredOperationState ?? 'unknown'));
        setInitialStopped(stopped);
        setInitialFailure(failed);
        setInitialTrip(trip);
        setHistory(toThreadMessages(detail.messages));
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
      initialFailureContent={initialFailureContent}
      initialOperationId={initialOperationId}
      initialStopped={initialStopped}
      initialOperationActive={initialOperationActive}
    />
  );
}

function ConversationThread({
  conversationId,
  initialMessages,
  initialTrip,
  initialFailure,
  initialFailureContent,
  initialOperationId,
  initialStopped,
  initialOperationActive,
}: {
  conversationId?: string;
  initialMessages: ThreadMessageLike[];
  initialTrip: Trip | null;
  initialFailure: boolean;
  initialFailureContent: string | null;
  initialOperationId: string | null;
  initialStopped: boolean;
  initialOperationActive: boolean;
}) {
  const router = useRouter();
  const routerRef = useRef(router);
  const [parseError, setParseError] = useState<string | null>(null);
  const [failedText, setFailedText] = useState<string | null>(null);
  // 生成任务：创建或重试后置位，驱动状态流订阅（G1/D5）
  const [activeGeneration, setActiveGeneration] = useState<ActiveGeneration | null>(() =>
    (initialTrip?.status === 'PLANNING' || (initialTrip?.revision?.mode === 'partial' && initialOperationActive)) && !initialFailure && !initialStopped
      ? { tripId: initialTrip.id, runId: initialTrip.run_id, token: 0 }
      : null,
  );
  const [generationProgress, setGenerationProgress] = useState<TripProgressEvent | null>(null);
  const [generationDraft, setGenerationDraft] = useState<{ token: number; event: TripDraftEvent } | null>(null);
  const generationProgressRef = useRef<TripProgressEvent | null>(null);
  const [trip, setTrip] = useState<Trip | null>(initialTrip);
  const [generatedPlan, setGeneratedPlan] = useState<Trip | null>(
    initialTrip?.status === 'GENERATED' ? initialTrip : null,
  );
  const [hasFailure, setHasFailure] = useState(initialFailure);
  const [hideHistoricalFailure, setHideHistoricalFailure] = useState(Boolean(initialTrip?.operation_id) && !initialFailure);
  const [liveFailure, setLiveFailure] = useState<Pick<ConversationMessage, 'id' | 'content'> | null>(
    initialFailureContent ? { id: 'persisted-generation-failure', content: initialFailureContent } : null,
  );
  const [streamDisconnected, setStreamDisconnected] = useState(false);
  const [hasMessages, setHasMessages] = useState(initialMessages.length > 0 || initialFailure);
  // 上一版方案快照（D6）：仅在本会话内触发生成时记录，用于微调回显的高亮比对。
  const [previousDays, setPreviousDays] = useState<Day[] | null>(null);
  const runTokenRef = useRef(0);
  const currentOperationRef = useRef(initialOperationId ?? initialTrip?.operation_id ?? null);
  // 当前会话 id：续聊模式由路由锁定；新建模式在首次提交时创建。
  const conversationIdRef = useRef<string | null>(conversationId ?? null);
  const [resolvedConversationId, setResolvedConversationId] = useState(conversationId ?? null);
  const draftIdRef = useRef<string | null>(null);
  const conversationInitRef = useRef<Promise<string | null> | null>(null);
  const pendingTurn = useRef<{ conversationId: string; text: string; messageId: string } | null>(null);
  const mountedRef = useRef(true);

  const [stopped, setStopped] = useState(initialStopped);
  const [restoring, setRestoring] = useState(initialOperationActive && !initialTrip);
  const previousPlanRef = useRef<Trip | null>(initialTrip?.status === 'GENERATED' ? initialTrip : null);
  const activity = usePlanningActivities(resolvedConversationId, trip?.operation_id ?? initialOperationId, activeGeneration !== null);
  const { onActivity, onOpen: onActivityOpen, refresh: refreshActivities, freeze: freezeActivities } = activity;
  const flowState = stopped ? (generatedPlan ? 'generated' : 'clarifying') : deriveFlowState({
    hasMessages,
    trip,
    hasFailure,
    generating: activeGeneration !== null,
    hasPlan: generatedPlan !== null,
  });

  const highlightedIds = useMemo(
    () => generatedPlan?.revision?.mode === 'partial' ? new Set<string>() : diffHighlightedItemIds(previousDays, generatedPlan?.days ?? []),
    [previousDays, generatedPlan],
  );
  // 微调回显：存在上一版快照说明本轮是在已有方案上的修改
  const isRefinement = previousDays !== null;

  useEffect(() => {
    mountedRef.current = true;
    return () => { mountedRef.current = false; };
  }, []);

  const getConversationId = useCallback(async () => {
    if (conversationIdRef.current) return conversationIdRef.current;
    if (!conversationInitRef.current) {
      const id = draftIdRef.current ?? crypto.randomUUID();
      draftIdRef.current = id;
      conversationInitRef.current = api.conversations
        .create({ client_conversation_id: id })
        .then((created) => {
          conversationIdRef.current = created.id;
          if (mountedRef.current) setResolvedConversationId(created.id);
          return created.id;
        })
        .catch(() => {
          conversationInitRef.current = null;
          return null;
        });
    }
    return conversationInitRef.current;
  }, []);

  /** 回查会话是否已写入失败消息，用于订阅中断时退出生成态（D8）。 */
  const refreshFailureState = useCallback(async () => {
    const currentConversationId = conversationIdRef.current;
    if (!currentConversationId) return;
    const operationId = trip?.operation_id ?? null;
    const refreshToken = runTokenRef.current;
    const isCurrent = () => mountedRef.current
      && currentOperationRef.current === operationId
      && runTokenRef.current === refreshToken
      && conversationIdRef.current === currentConversationId;
    try {
      if (trip?.operation_id) {
        const operation = await api.operations.get(trip.operation_id);
        if (!isCurrent() || !operationFailed(operation)) return;
        setLiveFailure({ id: 'persisted-generation-failure', content: '原行程生成已失败或中断，请重试。' });
        setHasFailure(true);
        setActiveGeneration(null);
      }
      const detail = await api.conversations.get(currentConversationId);
      if (!isCurrent()) return;
      const failure = detail.messages.findLast((message) => message.type === 'GENERATION_FAILED');
      if (failure) {
        setLiveFailure(failure);
        setHasFailure(true);
        setActiveGeneration(null);
      }
    } catch {
      // 回查失败不阻断对话
    }
  }, [trip]);

  const finishFailedGeneration = useCallback(() => {
    if (conversationIdRef.current) releaseExecution(conversationIdRef.current, currentOperationRef.current);
    setLiveFailure({ id: 'generation-failed', content: trip?.revision?.mode === 'partial' ? '本次修改未保存，原方案仍可查看。' : '行程生成失败，请重试。' });
    setHasFailure(true);
    setActiveGeneration(null);
    void refreshFailureState();
  }, [refreshFailureState, trip?.revision?.mode]);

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
        if (controller.signal.aborted || event.trip_id !== tripId) return;
        if (event.run_id && activeGeneration.runId && event.run_id !== activeGeneration.runId) return;
        if (event.operation_state === 'cancel_requested' || event.operation_state === 'cancelled') {
          freezeActivities(currentOperationRef.current);
          controller.abort();
          setActiveGeneration(null);
          setStopped(true);
          setGeneratedPlan(previousPlanRef.current);
          setHasFailure(false);
          setLiveFailure(null);
          setHideHistoricalFailure(true);
          return;
        }
        if (event.failed || event.status === 'GENERATED') void refreshActivities();
        if (event.failed) {
          // 生成失败（含任务被取消/超时）：退出生成态并回查失败消息，
          // 切到 failed 态（而非永远等待 GENERATED）。SSE 仅推状态，
          // 失败详情以会话内 GENERATION_FAILED 消息呈现（D8）。
          controller.abort();
          finishFailedGeneration();
          return;
        }
        if (event.status !== 'GENERATED' || (event.operation_state && event.operation_state !== 'succeeded')) return;
        if (conversationIdRef.current) releaseExecution(conversationIdRef.current, currentOperationRef.current);
        // 终态后从 API 读取正式发布的行程。
        controller.abort();
        notifyConversationsChanged();
        api.trips
          .get(tripId)
          .then((nextTrip) => {
            if (!mountedRef.current || runTokenRef.current !== activeGeneration.token) return;
            setTrip(nextTrip);
            if (nextTrip.status === 'GENERATED') setGeneratedPlan(nextTrip);
            setActiveGeneration(null);
          })
          .catch((error: unknown) => {
            if (!mountedRef.current || runTokenRef.current !== activeGeneration.token) return;
            if (error instanceof TypeError || (error instanceof ApiError && error.status >= 500)) {
              setStreamDisconnected(true);
              return;
            }
            setActiveGeneration(null);
            setParseError('行程已生成，但加载详情失败，请刷新重试。');
          });
      },
      controller.signal,
      (event) => {
        if (controller.signal.aborted || event.trip_id !== tripId) return;
        const accepted = acceptProgress(generationProgressRef.current, event);
        if (accepted === generationProgressRef.current) return;
        generationProgressRef.current = accepted;
        setGenerationProgress(accepted);
        if (accepted.stage === 'failed') {
          controller.abort();
          finishFailedGeneration();
        }
      },
      {
        onActivity,
        onOpen: onActivityOpen,
        operationId: currentOperationRef.current,
        runId: activeGeneration.runId,
        recoverOnStart: activeGeneration.recoverOnStart,
        onDraft: (event) => {
          if (controller.signal.aborted || runTokenRef.current !== activeGeneration.token ||
            event.trip_id !== tripId || (activeGeneration.runId && event.run_id !== activeGeneration.runId)) return;
          setGenerationDraft(previous =>
            previous?.token === activeGeneration.token && previous.event.run_id === event.run_id && previous.event.seq >= event.seq
              ? previous
              : { token: activeGeneration.token, event },
          );
        },
      },
    ).catch(() => {
      if (controller.signal.aborted) return;
      setStreamDisconnected(true);
      void refreshFailureState();
    });

    return () => {
      controller.abort();
    };
  }, [activeGeneration, finishFailedGeneration, refreshFailureState, onActivity, onActivityOpen, refreshActivities, freezeActivities]);

  const reconnectGeneration = useCallback(() => {
    if (!activeGeneration) return;
    setStreamDisconnected(false);
    runTokenRef.current += 1;
    setActiveGeneration({ ...activeGeneration, token: runTokenRef.current, recoverOnStart: true });
  }, [activeGeneration]);

  useEffect(() => {
    if (!streamDisconnected) return;
    const controller = new AbortController();
    onBrowserResume(reconnectGeneration, controller.signal);
    return () => controller.abort();
  }, [streamDisconnected, reconnectGeneration]);

  const onTurn = useCallback((turn: ConversationTurn) => {
    setStopped(false);
    setHasMessages(true);
    setParseError(null);
    setStreamDisconnected(false);
    setFailedText(null);
    notifyConversationsChanged();
    if (!conversationId && mountedRef.current && conversationIdRef.current) {
      router.replace(`/conversations/${conversationIdRef.current}`);
    }
    const partial = turn.revision?.mode === 'partial' && turn.revision.state === 'accepted';
    if (turn.trip?.status === 'PLANNING' || (partial && turn.trip)) {
      currentOperationRef.current = turn.trip.operation_id ?? null;
      previousPlanRef.current = generatedPlan;
      setPreviousDays(generatedPlan?.days ?? null);
      if (!partial) setGeneratedPlan(null);
      setHasFailure(false);
      setHideHistoricalFailure(true);
      setLiveFailure(null);
      setTrip(turn.trip);
      setGenerationProgress(null);
      generationProgressRef.current = null;
      runTokenRef.current += 1;
      setActiveGeneration({ tripId: turn.trip.id, runId: turn.trip.run_id, token: runTokenRef.current });
    }
  }, [conversationId, generatedPlan, router]);

  const onError = useCallback((error: unknown, text: string) => {
    setHasMessages(true);
    setParseError(accessErrorMessage(error));
    setFailedText(text);
    // 服务端可能已保存用户消息、但回复失败；重新读取摘要以反映真实状态。
    notifyConversationsChanged();
  }, []);

  const adapter = useMemo<ChatModelAdapter>(
    () => ({
      async *run(options) {
        yield* createRequirementAdapter({ onTurn, onError, getConversationId, pendingTurn,
        submission: () => {
          const id = conversationIdRef.current;
          if (!id) return null;
          const value = localStorage.getItem(`tripilot:dispatch:${id}`);
          if (!value) return null;
          localStorage.removeItem(`tripilot:dispatch:${id}`);
          return JSON.parse(value) as { operationId: string; epoch: string };
        },
        epoch: () => {
          const id = conversationIdRef.current;
          return id ? localStorage.getItem(`tripilot:stop-epoch:${id}`) ?? '' : '';
        },
        onOperation: (id) => {
          currentOperationRef.current = id;
          const conversation = conversationIdRef.current;
          if (conversation) localStorage.setItem(`tripilot:active-operation:${conversation}`, id);
        } }).run(options);
      },
    }),
    [onTurn, onError, getConversationId, pendingTurn],
  );

  // 行内重试只提交会话 ID，需求与 Trip 从服务端恢复。
  const retryingRef = useRef(false);
  const [retrying, setRetrying] = useState(false);
  const retryOperationId = useRef<string | null>(null);
  const retry = useCallback(async () => {
    const id = conversationIdRef.current;
    if (!id || retryingRef.current) return;
    retryingRef.current = true;
    setRetrying(true);
    const token = runTokenRef.current;
    try {
      const recovering = retryOperationId.current !== null;
      const operationId = retryOperationId.current ?? crypto.randomUUID();
      retryOperationId.current = operationId;
      currentOperationRef.current = operationId;
      localStorage.setItem(`tripilot:active-operation:${id}`, operationId);
      const sourceRun = trip?.revision?.mode === 'partial' ? trip.run_id ?? undefined : undefined;
      const submit = () => sourceRun ? api.conversations.retryGeneration(id, operationId, sourceRun) : api.conversations.retryGeneration(id, operationId);
      const retried = recovering
        ? await recoverOperation(operationId, submit, api.operations.get, api.trips.get)
        : await submit();
      if (token !== runTokenRef.current || operationWasStopped(id, operationId)) {
        if (cancellationPending(id) === operationId) {
          void cancelOperation(id, operationId).then(() => waitForCancellation(id)).catch(() => {});
        }
        retryOperationId.current = null;
        return;
      }
      retryOperationId.current = null;
      setStopped(false);
      currentOperationRef.current = retried.operation_id ?? null;
      setParseError(null);
      setStreamDisconnected(false);
      setHasFailure(false);
      setHideHistoricalFailure(true);
      setLiveFailure(null);
      setTrip(retried);
      setGenerationProgress(null);
      generationProgressRef.current = null;
      runTokenRef.current += 1;
      setActiveGeneration({ tripId: retried.id, runId: retried.run_id, token: runTokenRef.current });
    } catch (err) {
      if (token !== runTokenRef.current) { retryOperationId.current = null; return; }
      if (!preserveOperationId(err)) {
        releaseExecution(id, retryOperationId.current);
        retryOperationId.current = null;
      }
      setParseError(accessErrorMessage(err));
    } finally {
      retryingRef.current = false;
      setRetrying(false);
    }
  }, [trip]);

  const AssistantMessageComponent = useCallback(
    ({ children }: { children?: React.ReactNode }) => <FailureAwareAssistantMessage onRetry={retry} hideHistoricalFailure={hideHistoricalFailure}>{children}</FailureAwareAssistantMessage>,
    [retry, hideHistoricalFailure],
  );

  const runtime = useLocalRuntime(adapter, { initialMessages });

  useEffect(() => {
    if (!restoring || !initialOperationId || !resolvedConversationId) return;
    let disposed = false;
    let timer: ReturnType<typeof setTimeout>;
    const refresh = async () => {
      try {
        const operation = await api.operations.get(initialOperationId);
        if (disposed || operationWasStopped(resolvedConversationId, initialOperationId)) return;
        if (['cancel_requested', 'cancelled'].includes(operation.state)) {
          setStopped(true);
          setRestoring(false);
          return;
        }
        if (operation.state === 'succeeded' || operation.trip_id) {
          const detail = await api.conversations.get(resolvedConversationId);
          const restoredTrip = detail.trip_id ? await api.trips.get(detail.trip_id) : null;
          if (disposed || operationWasStopped(resolvedConversationId, initialOperationId)) return;
          runtime.thread.reset(toThreadMessages(detail.messages));
          setTrip(restoredTrip);
          if (restoredTrip?.status === 'GENERATED') setGeneratedPlan(restoredTrip);
          if (restoredTrip?.status === 'PLANNING' || (restoredTrip?.revision?.mode === 'partial' && ['dispatch_pending', 'queued', 'running', 'suspect'].includes(operation.state))) setActiveGeneration({ tripId: restoredTrip.id, runId: restoredTrip.run_id, token: runTokenRef.current });
          setRestoring(false);
          return;
        }
        if (operationFailed(operation)) { setRestoring(false); return; }
      } catch { /* Read-only recovery never resubmits an old turn. */ }
      if (!disposed) timer = setTimeout(() => void refresh(), 1000);
    };
    void refresh();
    return () => { disposed = true; clearTimeout(timer); };
  }, [restoring, initialOperationId, resolvedConversationId, runtime]);

  const stop = useCallback(() => {
    const id = conversationIdRef.current;
    if (id) localStorage.setItem(`tripilot:stop-epoch:${id}`, crypto.randomUUID());
    const operationId = (id ? localStorage.getItem(`tripilot:active-operation:${id}`) : null) ?? currentOperationRef.current;
    freezeActivities(operationId);
    runTokenRef.current += 1;
    setStopped(true);
    setRestoring(false);
    setRetrying(false);
    setGeneratedPlan(previousPlanRef.current ?? generatedPlan);
    runtime.thread.cancelRun();
    pendingTurn.current = null;
    setActiveGeneration(null);
    setGenerationProgress(null);
    setStreamDisconnected(false);
    setParseError(null);
    setFailedText(null);
    setHasFailure(false);
    setLiveFailure(null);
    setHideHistoricalFailure(true);
    if (!conversationId && id) routerRef.current.replace(`/conversations/${id}`);
    if (id && operationId) {
      const token = runTokenRef.current;
      void cancelOperation(id, operationId).then(() => waitForCancellation(id)).then(async (terminated) => {
        if (!terminated || !trip?.id || token !== runTokenRef.current) return;
        const restored = await api.trips.get(trip.id);
        if (token !== runTokenRef.current || !mountedRef.current) return;
        if (restored.status === 'GENERATED') {
          setTrip(restored);
          setGeneratedPlan(restored);
        }
      }).catch(() => {});
    }
  }, [runtime, pendingTurn, generatedPlan, trip, conversationId, freezeActivities]);

  useEffect(() => {
    const id = resolvedConversationId;
    if (!id) return;
    const receive = (event: StorageEvent) => {
      if (event.key !== `tripilot:cancel:${id}` || !event.newValue) return;
      if (currentOperationRef.current && event.newValue !== currentOperationRef.current) return;
      runTokenRef.current += 1;
      runtime.thread.cancelRun();
      setStopped(true);
      setActiveGeneration(null);
      setStreamDisconnected(false);
      setParseError(null);
      setHasFailure(false);
      setLiveFailure(null);
      setHideHistoricalFailure(true);
    };
    window.addEventListener('storage', receive);
    return () => window.removeEventListener('storage', receive);
  }, [resolvedConversationId, runtime]);

  const title = deriveConversationTitle(trip, firstUserMessageText(initialMessages));
  const dayCount = generatedPlan ? tripDayCount(generatedPlan) : 0;
  const startPlanning = flowState === 'empty' && !resolvedConversationId;
  const progressDisclosure = useRef<HTMLButtonElement>(null);
  const viewProgress = useCallback(() => {
    const button = progressDisclosure.current;
    if (!button) return;
    button.focus();
    if (button.getAttribute('aria-expanded') === 'false') button.click();
  }, []);

  const planSection = generatedPlan ? (
    <div className="hidden flex-col gap-6 pb-6 md:flex">
      {isRefinement && (
        <p className="text-center text-[13px] text-muted-foreground">··· 以上为之前的对话 ···</p>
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
  const processRuns = [...activity.runs];
  if (flowState === 'generating' && trip && !processRuns.some(run => run.operation_id === trip.operation_id && Boolean(trip.operation_id))) {
    processRuns.push({
      conversation_id: resolvedConversationId ?? '', trip_id: trip.id,
      operation_id: trip.operation_id ?? '', run_id: trip.run_id ?? generationProgress?.run_id ?? 'pending',
      trigger_message_id: runtime.thread.getState().messages.findLast(message => message.role === 'user')?.id ?? null,
      created_at: trip.created_at ?? '', started_at: null, finished_at: null,
      state: 'running', history_availability: 'available', revision: trip.revision,
    } as PlanningRun);
  }
  const currentProgressRun = stopped ? undefined : processRuns.findLast(run => run.operation_id === trip?.operation_id && runIsActive(run.state));
  const fallbackPlanRun = useMemo<PlanningRun | null>(() => {
    if (!generatedPlan) return null;
    const messages = runtime.thread.getState().messages.length ? runtime.thread.getState().messages : initialMessages;
    const createdAt = generatedPlan.created_at ? persistedUtcDate(generatedPlan.created_at).getTime() : NaN;
    const trigger = generatedPlan.run_id || generatedPlan.operation_id
      ? messages.findLast(message => message.role === 'user')
      : Number.isFinite(createdAt)
        ? messages.findLast(message => message.role === 'user' && message.createdAt && message.createdAt.getTime() <= createdAt)
        : messages.find(message => message.role === 'user');
    return {
      conversation_id: resolvedConversationId ?? '', trip_id: generatedPlan.id,
      operation_id: '', run_id: `plan-${generatedPlan.id}`,
      trigger_message_id: trigger?.id ?? null,
      created_at: Number.isFinite(createdAt) ? new Date(createdAt).toISOString() : '', started_at: null, finished_at: null,
      state: 'reserved', history_availability: 'legacy',
    };
  }, [generatedPlan, resolvedConversationId, runtime, initialMessages]);
  const publishedRunId = generatedPlan?.current_version_id ? generatedPlan.published_run_id : generatedPlan?.published_run_id ?? generatedPlan?.run_id;
  const resultRun = generatedPlan ? processRuns.find(run => run.trip_id === generatedPlan.id &&
    (publishedRunId ? run.run_id === publishedRunId : !generatedPlan.current_version_id && Boolean(generatedPlan.operation_id) && run.operation_id === generatedPlan.operation_id)) : undefined;
  const successfulRun = generatedPlan ? processRuns
    .filter(run => run.trip_id === generatedPlan.id && run.state === 'succeeded')
    .sort((a, b) => Date.parse(b.created_at) - Date.parse(a.created_at))[0] : undefined;
  const restoredPlan = Boolean(resultRun && ['cancelled', 'cancel_requested', 'failed'].includes(resultRun.state));
  const planRun = generatedPlan ? restoredPlan ? successfulRun : resultRun ??
    (generatedPlan.run_id || generatedPlan.operation_id ? undefined : successfulRun) : undefined;
  const { nextCursor, loadingMore, listError, loadMore } = activity;
  useEffect(() => {
    if (((publishedRunId && !resultRun) || (restoredPlan && !successfulRun)) && nextCursor && !loadingMore && !listError) loadMore();
  }, [publishedRunId, resultRun, restoredPlan, successfulRun, nextCursor, loadingMore, listError, loadMore]);
  const draft = activeGeneration && generationDraft?.token === activeGeneration.token ? generationDraft.event : null;
  const draftRun = draft && (processRuns.find(run => run.run_id === draft.run_id) ??
    processRuns.find(run => run.trip_id === draft.trip_id && run.operation_id === (trip?.operation_id ?? '')));
  const planningActivities = processRuns.map(run => ({ run, content: <><PlanningActivityBlock key={run.run_id}
    run={run} entries={activity.entries[run.run_id] ?? []}
    stopped={['cancel_requested', 'cancelled'].includes(run.state) || Boolean(resolvedConversationId && operationWasStopped(resolvedConversationId, run.operation_id)) || (stopped && run.operation_id === (trip?.operation_id ?? ''))}
    error={activity.errors[run.run_id]} onExpand={() => { void activity.backfill(run.run_id); }}
    disclosureRef={run === currentProgressRun ? progressDisclosure : undefined}
    progress={run.trip_id === activeGeneration?.tripId && run.operation_id === (trip?.operation_id ?? '') ? generationProgress : null} />
    {draft && run === draftRun && runIsActive(run.state) && draft.days.length > 0 &&
      <section aria-label="行程草稿" className="mt-3 hidden space-y-3 rounded-md border border-dashed border-border p-4 md:block">
        <p className="text-sm font-medium">{run.revision?.mode === 'partial'
          ? `${revisionScopeLabel(run.revision.scope)}修改草稿`
          : '行程草稿'}</p>
        {draft.days.map(day => (
          <div key={day.day_number}>
            <p className="text-sm font-medium">第 {day.day_number} 天</p>
            <ul className="mt-1 space-y-1 text-sm text-muted-foreground">
              {day.items.map((item, index) => (
                <li key={index} className="flex flex-wrap gap-x-2">
                  {item.start_time && <span>{item.start_time}{item.end_time ? `–${item.end_time}` : ''}</span>}
                  <span className="break-all">{item.name}</span>
                </li>
              ))}
            </ul>
          </div>
        ))}
      </section>}
    {run.state === 'succeeded' && run.result_version_id && !run.no_change
      ? <PublishedItinerary tripId={run.trip_id} versionId={run.result_version_id}
          initialTrip={generatedPlan?.current_version_id === run.result_version_id ? generatedPlan : undefined}
          current={trip?.current_version_id === run.result_version_id} />
      : !run.no_change && run === planRun && planSection}
    {run.revision?.mode === 'partial' && run.state === 'succeeded' && run.result_version_id && <ItineraryRevisionDiff tripId={run.trip_id} versionId={run.result_version_id} scope={run.revision.scope} noChange={run.no_change} />}</> }));
  if (generatedPlan && !planRun && fallbackPlanRun) planningActivities.push({
    run: restoredPlan || generatedPlan.current_version_id ? { ...fallbackPlanRun, trigger_message_id: null } : fallbackPlanRun,
    content: <>{planSection}</>,
  });
  const beforeMessages = useMemo(() => <>
    {activity.nextCursor && <button type="button" onClick={activity.loadMore} disabled={activity.loadingMore} className="mb-4 text-sm text-primary underline">查看更早的规划过程</button>}
    {activity.listError && <button type="button" onClick={() => { void activity.refresh(); }} className="mb-4 text-sm text-muted-foreground underline">过程暂时无法读取，重新读取过程</button>}
  </>, [activity]);
  const threadComponents = useMemo(() => ({
    Welcome: ConversationWelcome,
    AssistantMessage: AssistantMessageComponent,
    composerPlaceholder: COMPOSER_PLACEHOLDER[flowState],
    composer: <PlanningComposer runtime={runtime.thread} conversationId={resolvedConversationId}
      busy={activeGeneration !== null || restoring || retrying} placeholder={COMPOSER_PLACEHOLDER[flowState]} onStop={stop}
      onViewProgress={currentProgressRun ? viewProgress : undefined} startPlanning={startPlanning} />,
    afterMessages: hasFailure && liveFailure ? (
      <div className="pb-6"><GenerationFailureBubble message={liveFailure} onRetry={retry} /></div>
    ) : null,
    planningActivities,
    beforeMessages,
  }), [AssistantMessageComponent, flowState, hasFailure, liveFailure, retry, runtime, resolvedConversationId, activeGeneration, restoring, retrying, stop, currentProgressRun, viewProgress, startPlanning, planningActivities, beforeMessages]);

  return (
    <AssistantRuntimeProvider runtime={runtime}>
      <div className={`flex h-full min-h-0 flex-col ${startPlanning ? 'tripilot-mobile-home' : ''}`}>
        {flowState !== 'empty' && (
          <ConversationHeader
            title={title}
            state={flowState}
            hasPublishedPlan={generatedPlan !== null}
            publishedDayCount={generatedPlan?.days.length ?? 0}
            revisionLabel={activeGeneration && trip?.revision?.mode === 'partial' ? revisionScopeLabel(trip.revision.scope) : undefined}
            conversationId={conversationId ?? resolvedConversationId}
          />
        )}

        {/* 会话区可滚动，composer 由 Thread 固定在 Viewport 下方常驻（D9） */}
        <div className="relative min-h-0 flex-1">
          <div className="h-full">
            <StableThread components={threadComponents} />
          </div>
        </div>

        {parseError && (
          <div className="mx-auto w-full max-w-2xl rounded-md border border-dashed p-4 text-sm text-muted-foreground">
            <p data-testid="access-error">{parseError}</p>
            <p className="mt-1">需求已保留，你可以稍后手动重试。</p>
            {failedText && (
              <button
                type="button"
                className="mt-2 text-primary underline"
                onClick={() => {
                  runtime.thread.composer.setText(failedText);
                  runtime.thread.composer.send();
                  setFailedText(null);
                }}
              >
                重试发送
              </button>
            )}
          </div>
        )}


        {streamDisconnected && activeGeneration && (
          <div className="mx-auto w-full max-w-2xl px-4 py-2 text-sm text-muted-foreground">
            <p>暂时无法读取规划进度或结果。</p>
            <button
              type="button"
              className="mt-1 text-primary underline"
              onClick={reconnectGeneration}
            >
              重新连接
            </button>
          </div>
        )}


      </div>
    </AssistantRuntimeProvider>
  );
}
