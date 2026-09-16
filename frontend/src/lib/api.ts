// frontend/src/lib/api.ts
import {
  ApiError,
  ConversationDetail,
  ConversationMessage,
  ConversationSummary,
  CreateTripRequest,
  ParsedRequirement,
  ParseRequirementRequest,
  Trip,
  TripStatus,
  User,
} from '@/types';

const API_BASE = process.env.NEXT_PUBLIC_API_URL || 'https://localhost:8000/api/v1';

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    ...options,
    credentials: 'include',
    headers: {
      'Content-Type': 'application/json',
      ...options?.headers,
    },
  });

  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new ApiError(
      body.message || '请求失败',
      res.status,
      body.error || 'unknown',
    );
  }

  if (res.status === 204) return undefined as T;
  return res.json();
}

export interface TripStatusEvent {
  trip_id: string;
  status: TripStatus;
  /** 生成失败（含任务被取消/超时）：前端据此切到 failed 态，而非永远等待 GENERATED。 */
  failed?: boolean;
  // generation-hardening D4：行程创建时间，前端据其算「已等待 Xs」（与 trip.created_at 同源）。
  created_at?: string | null;
}

function parseSseFrame(frame: string): TripStatusEvent | null {
  const dataLine = frame.split('\n').find((line) => line.startsWith('data:'));
  if (!dataLine) return null;
  try {
    return JSON.parse(dataLine.slice(5).trim());
  } catch {
    return null;
  }
}

/**
 * 通过 fetch + ReadableStream 订阅行程状态流。
 * 原生 EventSource 跨域不携带 cookie，故用 fetch 并显式 credentials:'include'。
 */
export async function streamTripStatus(
  id: string,
  onEvent: (event: TripStatusEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  const res = await fetch(`${API_BASE}/trips/${id}/stream`, {
    credentials: 'include',
    signal,
  });

  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new ApiError(body.message || '请求失败', res.status, body.error || 'unknown');
  }

  const reader = res.body?.getReader();
  if (!reader) return;

  const decoder = new TextDecoder();
  let buffer = '';

  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const frames = buffer.split('\n\n');
      buffer = frames.pop() ?? '';
      for (const frame of frames) {
        const event = parseSseFrame(frame);
        if (event) onEvent(event);
      }
    }
  } finally {
    reader.releaseLock();
  }
}

export const api = {
  auth: {
    register: (data: { email: string; password: string; display_name?: string }) =>
      request<User>('/auth/register', {
        method: 'POST',
        body: JSON.stringify(data),
      }),
    login: (data: { email: string; password: string }) =>
      request<User>('/auth/login', {
        method: 'POST',
        body: JSON.stringify(data),
      }),
    logout: () =>
      request<void>('/auth/logout', { method: 'POST' }),
    me: () =>
      request<User>('/auth/refresh', { method: 'POST' }),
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
    get: (id: string) => request<Trip>(`/trips/${id}`),
    create: (data: CreateTripRequest) => {
      // conversation-native-ui D3：缺失 conversation_id 时发出前拦截，不调后端（避免 400）。
      if (!data.conversation_id) {
        return Promise.reject(
          new ApiError('conversation_id is required to create a trip', 400, 'conversation_required'),
        );
      }
      return request<Trip>('/trips', {
        method: 'POST',
        body: JSON.stringify(data),
      });
    },
    parse: (data: ParseRequirementRequest) =>
      request<ParsedRequirement>('/trips/parse', {
        method: 'POST',
        body: JSON.stringify(data),
      }),
    delete: (id: string) =>
      request<void>(`/trips/${id}`, { method: 'DELETE' }),
  },
  conversations: {
    create: () =>
      request<ConversationSummary>('/conversations', {
        method: 'POST',
        body: JSON.stringify({}),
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
    delete: (id: string) =>
      request<void>(`/conversations/${id}`, { method: 'DELETE' }),
  },
};
