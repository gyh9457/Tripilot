import { parseActivity, type PlanningActivity, type PlanningRunsPage, type PlanningActivitiesPage } from '@/lib/planning-activity';
// frontend/src/lib/api.ts
import {
  ApiError,
  ConversationDetail,
  ConversationMessage,
  ConversationSummary,
  ConversationTurn,
  CreateTripRequest,
  ParsedRequirement,
  OperationStatus,
  ParseRequirementRequest,
  Trip,
  TripStatus,
  ItineraryVersion,
  ItineraryVersionDiff,
  User,
} from '@/types';

import { operationFailed, submitOperation } from '@/lib/operation-recovery';
import { onBrowserResume } from '@/lib/browser-resume';

const API_BASE = process.env.NEXT_PUBLIC_API_URL || 'https://localhost:8000/api/v1';

let authEpoch = 0;
let invalidated = false;
const authListeners = new Set<() => void>();
const activeRequests = new Set<AbortController>();
const activeStreams = new Set<() => void>();

export function subscribeAuthInvalidated(listener: () => void): () => void {
  authListeners.add(listener);
  return () => {
    authListeners.delete(listener);
  };
}

export function beginAuthSession(): void {
  authEpoch += 1;
  invalidated = false;
  for (const controller of activeRequests) controller.abort();
  for (const close of activeStreams) close();
}

export function invalidateAuthSession(): void {
  if (invalidated) return;
  beginAuthSession();
  invalidated = true;
  if (typeof localStorage !== 'undefined') {
    Object.keys(localStorage).filter((key) => key.startsWith('tripilot:')).forEach((key) => localStorage.removeItem(key));
  }
  for (const listener of authListeners) listener();
}

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const protectedRequest = !path.startsWith('/auth/');
  if (protectedRequest && invalidated) throw new DOMException('Session invalidated', 'AbortError');
  const epoch = authEpoch;
  const controller = new AbortController();
  if (protectedRequest) activeRequests.add(controller);
  const abortFromCaller = () => controller.abort();
  if (protectedRequest && options?.signal) {
    if (options.signal.aborted) controller.abort();
    else options.signal.addEventListener('abort', abortFromCaller, { once: true });
  }
  const assertCurrent = () => {
    if (protectedRequest && epoch !== authEpoch)
      throw new DOMException('Session changed', 'AbortError');
    if (protectedRequest && controller.signal.aborted)
      throw new DOMException('Request aborted', 'AbortError');
  };
  try {
    const res = await fetch(`${API_BASE}${path}`, {
      ...options,
      signal: protectedRequest ? controller.signal : options?.signal,
      credentials: 'include',
      headers: { 'Content-Type': 'application/json', ...options?.headers },
    });
    assertCurrent();
    if (!res.ok) {
      const body = await res.json().catch(() => ({}));
      assertCurrent();
      if (protectedRequest && res.status === 401) invalidateAuthSession();
      const retryHeader = res.headers?.get('Retry-After');
      const retryAfter = retryHeader ? Number(retryHeader) : undefined;
      throw new ApiError(
        body.message || '请求失败',
        res.status,
        body.error || 'unknown',
        body.reset_at,
        retryAfter !== undefined && Number.isFinite(retryAfter) ? retryAfter : undefined,
        body.operation_id,
        body.run_id,
      );
    }
    if (res.status === 204) return undefined as T;
    const body = await res.json();
    assertCurrent();
    return body;
  } finally {
    options?.signal?.removeEventListener('abort', abortFromCaller);
    activeRequests.delete(controller);
  }
}

// HttpOnly cookies are shared across pages. Hold one origin-wide lock until
// the whole response is consumed, so old refresh cannot overwrite a new login.
let authRequestQueue: Promise<void> = Promise.resolve();
function authRequest<T>(path: string, options?: RequestInit): Promise<T> {
  const result = authRequestQueue.then(async () => {
    if (typeof navigator === 'undefined' || !navigator.locks) {
      throw new ApiError(
        '浏览器不支持安全登录，请使用 HTTPS 地址及新版 Chrome、Edge、Firefox 或 Safari。',
        503,
        'auth_coordination_unavailable',
      );
    }
    return await navigator.locks.request('tripilot-auth-cookie-writer', () => request<T>(path, options));
  });
  authRequestQueue = result.then(() => undefined, () => undefined);
  return result;
}

export interface TripStatusEvent {
  trip_id: string;
  status: TripStatus;
  /** 生成失败（含任务被取消/超时）：前端据此切到 failed 态，而非永远等待 GENERATED。 */
  failed?: boolean;
  operation_id?: string | null;
  run_id?: string | null;
  operation_state?: import('@/types').OperationState;
  // generation-hardening D4：行程创建时间，前端据其算「已等待 Xs」（与 trip.created_at 同源）。
  created_at?: string | null;
}

export interface TripProgressEvent {
  trip_id: string;
  run_id: string;
  stage: 'queued' | 'started' | 'gathering_information' | 'generating' | 'validating' | 'enriching' | 'saving' | 'completed' | 'failed';
  seq: number;
  occurred_at: string;
}

export interface TripDraftEvent {
  trip_id: string;
  run_id: string;
  seq: number;
  days: {
    day_number: number;
    items: { name: string; start_time?: string; end_time?: string }[];
  }[];
}

/**
 * 通过原生 EventSource 订阅行程状态流。
 *
 * 端点为 GET + HttpOnly cookie 鉴权：用 withCredentials:true 跨域携带 cookie。
 * 原生 EventSource 不支持自定义 header，但 cookie 凭据可经此参数携带，
 * 重连限制为最多三次或持续断连30秒，并以持久化状态补齐丢失的进度。
 *
 * 后端以命名事件 `event: status` 推送，故用 addEventListener('status', …) 接收
 * （用 onmessage 收不到带名字的事件）。
 */
export function streamTripStatus(
  id: string,
  onEvent: (event: TripStatusEvent) => void,
  signal?: AbortSignal,
  onProgress?: (event: TripProgressEvent) => void,
  activity?: {
    onActivity: (event: PlanningActivity) => void;
    onOpen?: () => void;
    onDraft?: (event: TripDraftEvent) => void;
    operationId?: string | null;
    runId?: string | null;
    recoverOnStart?: boolean;
  },
): Promise<void> {
  if (invalidated) return Promise.resolve();
  return new Promise<void>((resolve, reject) => {
    const es = new EventSource(`${API_BASE}/trips/${id}/stream`, {
      withCredentials: true,
    });

    const probeController = new AbortController();
    let settled = false;
    let reconnects = 0;
    let reconnectTimer: ReturnType<typeof setTimeout> | undefined;
    let lastFrameAt = Date.now();
    const watchdog = setInterval(() => {
      if (Date.now() - lastFrameAt >= 15_000) void recoverStatus();
    }, 15_000);
    const finish = (ok: boolean, err?: ApiError) => {
      if (settled) return;
      settled = true;
      es.close();
      probeController.abort();
      clearTimeout(reconnectTimer);
      clearInterval(watchdog);
      signal?.removeEventListener('abort', onAbort);
      activeStreams.delete(onAbort);
      if (ok) resolve();
      else reject(err);
    };

    const onAbort = () => finish(true);
    activeStreams.add(onAbort);
    if (signal) {
      if (signal.aborted) return finish(true);
      signal.addEventListener('abort', onAbort, { once: true });
    }

    const resumeConnection = () => {
      if (settled) return;
      clearTimeout(reconnectTimer);
      reconnectTimer = undefined;
      lastFrameAt = Date.now();
    };
    es.addEventListener('open', () => { resumeConnection(); if (!settled) activity?.onOpen?.(); });
    es.addEventListener('activity', (e) => {
      if (settled) return;
      try {
        const event = parseActivity(JSON.parse((e as MessageEvent).data));
        if (!event || event.trip_id !== id) return;
        resumeConnection();
        activity?.onActivity(event);
      } catch { /* Ignore invalid activity frames independently of status. */ }
    });

    es.addEventListener('draft', (e) => {
      if (settled || !activity?.onDraft) return;
      try {
        const event = JSON.parse((e as MessageEvent).data) as TripDraftEvent;
        if (event.trip_id !== id || typeof event.run_id !== 'string' || !event.run_id ||
          !Number.isInteger(event.seq) || event.seq < 1 || !Array.isArray(event.days) ||
          !event.days.every(day => day && Number.isInteger(day.day_number) && day.day_number > 0 &&
            Array.isArray(day.items) && day.items.every(item => item && typeof item.name === 'string' &&
              (item.start_time === undefined || typeof item.start_time === 'string') &&
              (item.end_time === undefined || typeof item.end_time === 'string')))) return;
        resumeConnection();
        activity.onDraft(event);
      } catch { /* Ignore malformed drafts independently of generation status. */ }
    });

    es.addEventListener('status', (e) => {
      if (settled) return;
      const data = (e as MessageEvent).data;
      try {
        const event = JSON.parse(data) as TripStatusEvent;
        if (event.trip_id !== id || !['PLANNING', 'GENERATED'].includes(event.status)) return;
        if ((activity?.operationId && event.operation_id && activity.operationId !== event.operation_id) ||
          (activity?.runId && event.run_id && activity.runId !== event.run_id)) {
          void recoverStatus();
          return;
        }
        resumeConnection();
        onEvent(event);
        if (event.failed || (event.status === 'GENERATED' && (!event.operation_state || event.operation_state === 'succeeded')) || ['cancel_requested', 'cancelled'].includes(event.operation_state ?? '')) finish(true);
      } catch {
        // 忽略格式异常的帧，不中断整条流
      }
    });

    es.addEventListener('progress', (e) => {
      if (settled) return;
      try {
        const event = JSON.parse((e as MessageEvent).data) as TripProgressEvent;
        if (event.trip_id !== id || !event.run_id || !Number.isInteger(event.seq)) return;
        if (activity?.runId && activity.runId !== event.run_id) return;
        resumeConnection();
        onProgress?.(event);
      } catch {
        // 忽略格式异常的帧
      }
    });

    // SSE is only a subscription; recovery reads never resubmit/cancel generation.
    let probing = false;
    const recoverStatus = async () => {
      if (settled || probing) return;
      probing = true;
      try {
        const trip = await api.trips.get(id, probeController.signal);
        if (settled) return;
        const operationId = activity?.operationId ?? trip.operation_id;
        if (operationId) {
          const operation = await api.operations.get(operationId, probeController.signal);
          if (settled) return;
          const event = { trip_id: id, status: trip.status, operation_id: operation.operation_id, run_id: operation.run_id, operation_state: operation.state };
          if (['cancel_requested', 'cancelled'].includes(operation.state)) {
            onEvent(event);
            finish(true);
          } else if (operationFailed(operation)) {
            onEvent({ ...event, failed: true });
            finish(true);
          } else if (operation.state === 'succeeded' && (trip.status === 'GENERATED' || operationId !== trip.operation_id)) {
            onEvent({ ...event, status: 'GENERATED' });
            finish(true);
          }
        } else if (trip.status === 'GENERATED') {
          onEvent({ trip_id: id, status: 'GENERATED' });
          finish(true);
        }
      } catch (err) {
        if (!settled && err instanceof ApiError && err.status >= 400 && err.status < 500) finish(false, err);
      } finally {
        probing = false;
      }
    };
    const exhaustReconnects = () => finish(false, new ApiError(
      '进度连接已断开，请手动重新连接。', 503, 'stream_reconnect_exhausted',
    ));
    es.onerror = () => {
      if (settled) return;
      reconnects += 1;
      if (reconnects > 3) {
        exhaustReconnects();
        return;
      }
      reconnectTimer ??= setTimeout(exhaustReconnects, 30_000);
      void recoverStatus();
    };
    onBrowserResume(() => void recoverStatus(), probeController.signal);
    if (activity?.recoverOnStart) void recoverStatus();
  });
}

export interface ModelUsage {
  used: number;
  limit: number;
  remaining: number;
  reset_at: string;
}

export const api = {
  knowledgeEvals: {
    access: () => request<{ allowed: boolean }>('/internal/knowledge-evals/access'),
    runs: () => request<{ runs: import('@/lib/knowledge-evals').EvalRunSummary[] }>('/internal/knowledge-evals/runs'),
    run: (id: string) => request<import('@/lib/knowledge-evals').EvalRun>(`/internal/knowledge-evals/runs/${encodeURIComponent(id)}`),
    compare: (id: string, baseline: string) => request<import('@/lib/knowledge-evals').EvalComparison>(`/internal/knowledge-evals/runs/${encodeURIComponent(id)}/compare/${encodeURIComponent(baseline)}`),
    review: (id: string, row: number, data: { judgments: import('@/lib/knowledge-evals').Judgments; notes: string }) => request<import('@/lib/knowledge-evals').EvalReview>(`/internal/knowledge-evals/runs/${encodeURIComponent(id)}/reviews/${row}`, { method: 'PUT', body: JSON.stringify(data) }),
  },
  operations: {
    get: (id: string, signal?: AbortSignal) => request<OperationStatus>(`/operations/${id}`, { signal }),
    cancel: (id: string) => request<OperationStatus>(`/operations/${id}/cancel`, { method: 'POST' }),
  },
  usage: { me: () => request<ModelUsage>('/usage/me') },
  auth: {
    register: (data: { email: string; password: string; display_name?: string }) =>
      authRequest<User>('/auth/register', {
        method: 'POST',
        body: JSON.stringify(data),
      }),
    login: (data: { email: string; password: string }) =>
      authRequest<User>('/auth/login', {
        method: 'POST',
        body: JSON.stringify(data),
      }),
    logout: () => authRequest<void>('/auth/logout', { method: 'POST' }),
    me: () => authRequest<User>('/auth/refresh', { method: 'POST' }),
    forgotPassword: (email: string) =>
      request<void>('/auth/forgot-password', {
        method: 'POST',
        body: JSON.stringify({ email }),
      }),
    resetPassword: (token: string, password: string) =>
      request<void>('/auth/reset-password', {
        method: 'POST',
        body: JSON.stringify({ token, password }),
      }),
  },
  trips: {
    version: (id: string, versionId: string, signal?: AbortSignal) =>
      request<ItineraryVersion>(`/trips/${id}/versions/${versionId}`, { signal }),
    versionDiff: (id: string, versionId: string, signal?: AbortSignal) =>
      request<ItineraryVersionDiff>(`/trips/${id}/versions/${versionId}/diff`, { signal }),
    activities: (id: string, runId: string, afterSeq = 0, signal?: AbortSignal) =>
      request<PlanningActivitiesPage>(`/trips/${id}/runs/${runId}/activities?after_seq=${afterSeq}&limit=100`, { signal }),
    get: (id: string, signal?: AbortSignal) => request<Trip>(`/trips/${id}`, { signal }),
    create: (data: CreateTripRequest, operationId: string) => {
      // conversation-native-ui D3：缺失 conversation_id 时发出前拦截，不调后端（避免 400）。
      if (!data.conversation_id) {
        return Promise.reject(
          new ApiError(
            'conversation_id is required to create a trip',
            400,
            'conversation_required',
          ),
        );
      }
      return submitOperation(operationId, () => request<Trip>('/trips', {
        method: 'POST',
        headers: { 'Idempotency-Key': operationId },
        body: JSON.stringify(data),
      }), api.operations.get, api.trips.get);
    },
    parse: (data: ParseRequirementRequest, operationId: string) =>
      submitOperation(operationId, () => request<ParsedRequirement>('/trips/parse', {
        method: 'POST',
        headers: { 'Idempotency-Key': operationId },
        body: JSON.stringify(data),
      }), api.operations.get),
    delete: (id: string) => request<void>(`/trips/${id}`, { method: 'DELETE' }),
  },
  conversations: {
    planningRuns: (id: string, before?: string, signal?: AbortSignal) =>
      request<PlanningRunsPage>(`/conversations/${id}/planning-runs?limit=20${before ? `&before=${encodeURIComponent(before)}` : ''}`, { signal }),
    turn: (id: string, messageId: string, text: string, signal?: AbortSignal) =>
      request<ConversationTurn>(`/conversations/${id}/turns`, {
        method: 'POST',
        body: JSON.stringify({ message_id: messageId, text }),
        signal,
      }),
    retryGeneration: (id: string, operationId: string, sourceRunId?: string) =>
      submitOperation(operationId, () => request<Trip>(`/conversations/${id}/generation/retry${sourceRunId ? `?source_run_id=${encodeURIComponent(sourceRunId)}` : ''}`, {
        method: 'POST', headers: { 'Idempotency-Key': operationId },
      }), api.operations.get, api.trips.get),
    create: (data: { client_conversation_id?: string } = {}) =>
      request<ConversationSummary>('/conversations', {
        method: 'POST',
        body: JSON.stringify(data),
      }),
    list: () => request<ConversationSummary[]>('/conversations'),
    get: (id: string) => request<ConversationDetail>(`/conversations/${id}`),
    append: (id: string, role: 'user' | 'assistant', content: string) =>
      request<ConversationMessage>(`/conversations/${id}/messages`, {
        method: 'POST',
        body: JSON.stringify({ role, content }),
      }),
    rename: (id: string, title: string) =>
      request<ConversationSummary>(`/conversations/${id}`, {
        method: 'PATCH',
        body: JSON.stringify({ title }),
      }),
    delete: (id: string) => request<void>(`/conversations/${id}`, { method: 'DELETE' }),
  },
};
