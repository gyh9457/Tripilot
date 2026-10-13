import { beforeEach, describe, expect, it, vi } from 'vitest';
import { api, beginAuthSession, subscribeAuthInvalidated } from '@/lib/api';
import { ApiError } from '@/types';
const fetchMock = vi.fn();
const response = (status: number, body = {}) => ({
  ok: status < 400,
  status,
  json: async () => body,
  headers: new Headers(),
});
beforeEach(() => {
  vi.stubGlobal('fetch', fetchMock);
  fetchMock.mockReset();
  beginAuthSession();
});
describe('access safety', () => {
  it('merges protected 401 and ignores login credential failures', async () => {
    const invalidated = vi.fn();
    const unsubscribe = subscribeAuthInvalidated(invalidated);
    fetchMock.mockResolvedValue(response(401));
    await expect(api.auth.login({ email: 'x', password: 'x' })).rejects.toBeInstanceOf(ApiError);
    expect(invalidated).not.toHaveBeenCalled();
    await Promise.allSettled([api.conversations.list(), api.conversations.list()]);
    expect(invalidated).toHaveBeenCalledTimes(1);
    unsubscribe();
  });
  it('ignores a previous session 401 after a new login', async () => {
    const invalidated = vi.fn();
    const unsubscribe = subscribeAuthInvalidated(invalidated);
    let resolve!: (value: unknown) => void;
    fetchMock.mockReturnValueOnce(
      new Promise((r) => {
        resolve = r;
      }),
    );
    const old = api.conversations.list();
    beginAuthSession();
    resolve(response(401));
    await expect(old).rejects.toMatchObject({ name: 'AbortError' });
    expect(invalidated).not.toHaveBeenCalled();
    unsubscribe();
  });
  it('rejects late successful protected data after invalidation', async () => {
    let resolve!: (value: unknown) => void;
    fetchMock
      .mockReturnValueOnce(
        new Promise((r) => {
          resolve = r;
        }),
      )
      .mockResolvedValueOnce(response(401));
    const old = api.conversations.list();
    await expect(api.trips.get('x')).rejects.toBeInstanceOf(ApiError);
    resolve(response(200, [{ id: 'private' }]));
    await expect(old).rejects.toMatchObject({ name: 'AbortError' });
  });
  it.each([403, 404, 429, 503])('does not invalidate on %s', async (status) => {
    const invalidated = vi.fn();
    const unsubscribe = subscribeAuthInvalidated(invalidated);
    fetchMock.mockResolvedValue(response(status));
    await expect(api.conversations.list()).rejects.toBeInstanceOf(ApiError);
    expect(invalidated).not.toHaveBeenCalled();
    unsubscribe();
  });
  it('keeps structured quota reset and rate retry metadata', async () => {
    fetchMock.mockResolvedValue({
      ...response(429, { error: 'model_quota_exceeded', reset_at: '2026-10-14T00:00:00+00:00' }),
      headers: new Headers({ 'Retry-After': '60' }),
    });
    await expect(api.trips.get('x')).rejects.toMatchObject({
      resetAt: '2026-10-14T00:00:00+00:00',
      retryAfter: 60,
    });
  });
});

it('blocks new protected requests after invalidation until new login', async () => {
  fetchMock.mockResolvedValue(response(401));
  await expect(api.conversations.list()).rejects.toBeInstanceOf(ApiError);
  fetchMock.mockClear();
  await expect(api.conversations.list()).rejects.toMatchObject({ name: 'AbortError' });
  expect(fetchMock).not.toHaveBeenCalled();
});
