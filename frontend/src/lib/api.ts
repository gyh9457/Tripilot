// frontend/src/lib/api.ts
import { ApiError, CreateTripRequest, Trip, UpdateTripRequest, User } from '@/types';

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
  },
  trips: {
    list: () => request<Trip[]>('/trips'),
    get: (id: string) => request<Trip>(`/trips/${id}`),
    create: (data: CreateTripRequest) =>
      request<Trip>('/trips', {
        method: 'POST',
        body: JSON.stringify(data),
      }),
    update: (id: string, data: UpdateTripRequest) =>
      request<Trip>(`/trips/${id}`, {
        method: 'PATCH',
        body: JSON.stringify(data),
      }),
    delete: (id: string) =>
      request<void>(`/trips/${id}`, { method: 'DELETE' }),
  },
};
