import { beforeEach, describe, expect, it, vi } from 'vitest';
import { api, beginAuthSession } from '@/lib/api';
import { accessErrorMessage } from '@/lib/access-errors';
import { ApiError } from '@/types';

const fetchMock = vi.fn();
const response = (status: number, body: unknown) => ({
  ok: status < 400, status, json: async () => body, headers: new Headers(),
});
const key = '2234e783-4822-43db-a8ab-7ebdfd44cecd';
const trip = { id: 'trip', status: 'PLANNING' };

beforeEach(() => {
  beginAuthSession();
  fetchMock.mockReset();
  vi.stubGlobal('fetch', fetchMock);
});

describe('operation identity at the HTTP boundary', () => {
  it('reads immutable versions and diffs and identifies a partial retry source', async () => {
    fetchMock.mockResolvedValue(response(200, trip));
    await api.trips.version('trip', 'version');
    await api.trips.versionDiff('trip', 'version');
    await api.conversations.retryGeneration('conversation', key, 'source-run');
    expect(fetchMock.mock.calls.map(([url]) => url.split('/api/v1')[1])).toEqual([
      '/trips/trip/versions/version', '/trips/trip/versions/version/diff',
      '/conversations/conversation/generation/retry?source_run_id=source-run',
    ]);
    expect(fetchMock.mock.calls[2][1].headers['Idempotency-Key']).toBe(key);
  });

  it('carries caller-owned UUIDs on all direct paid mutation entrances', async () => {
    fetchMock.mockResolvedValue(response(200, trip));
    await api.trips.parse({ text: '去东京' }, key);
    await api.trips.create({
      destination: { city: '东京', country: '日本' },
      date_range: { start_date: '2026-10-01', end_date: '2026-10-02' },
      preferences: { interests: [], pace: 'moderate', budget_level: 'medium' },
      conversation_id: 'conversation',
    }, key);
    await api.conversations.retryGeneration('conversation', key);
    expect(fetchMock.mock.calls.map(([, init]) => init.headers['Idempotency-Key'])).toEqual([key, key, key]);
  });

  it('recovers an accepted retry after losing its response instead of submitting a replacement', async () => {
    fetchMock.mockRejectedValueOnce(new TypeError('lost response'))
      .mockResolvedValueOnce(response(200, { operation_id: key, state: 'running', trip_id: 'trip' }))
      .mockResolvedValueOnce(response(200, trip));
    expect(await api.conversations.retryGeneration('conversation', key)).toEqual(trip);
    expect(fetchMock.mock.calls.map(([url]) => url.split('/api/v1')[1])).toEqual([
      '/conversations/conversation/generation/retry', `/operations/${key}`, '/trips/trip',
    ]);
  });

  it('retries at most once with the same key when the first submission never arrived', async () => {
    fetchMock.mockRejectedValueOnce(new TypeError('offline'))
      .mockResolvedValueOnce(response(404, { error: 'not_found' }))
      .mockRejectedValueOnce(new TypeError('offline'));
    await expect(api.trips.parse({ text: '去东京' }, key)).rejects.toBeInstanceOf(TypeError);
    const posts = fetchMock.mock.calls.filter(([, init]) => init.method === 'POST');
    expect(posts).toHaveLength(2);
    expect(posts.map(([, init]) => init.headers['Idempotency-Key'])).toEqual([key, key]);
  });

  it.each([409, 429, 503])('does not retry a server refusal with status %s', async (status) => {
    fetchMock.mockResolvedValue(response(status, { error: 'admission_unavailable', operation_id: key, run_id: 'run' }));
    await expect(api.conversations.retryGeneration('conversation', key)).rejects.toMatchObject({
      status, operationId: key, runId: 'run',
    });
    expect(fetchMock).toHaveBeenCalledOnce();
  });
});

describe('capacity recovery messages', () => {
  it.each([
    ['operation_in_progress', '处理中'],
    ['generation_in_progress', '生成'],
    ['idempotency_conflict', '冲突'],
    ['user_concurrency_exceeded', '其他操作'],
    ['system_capacity_exceeded', '繁忙'],
    ['external_capacity_unavailable', '繁忙'],
    ['admission_unavailable', '确认'],
    ['queue_unavailable', '派发'],
  ])('explains %s without exposing backend details', (code, expected) => {
    const text = accessErrorMessage(new ApiError('sensitive internal error', 503, code));
    expect(text).toContain(expected);
    expect(text).not.toContain('sensitive internal');
  });
});
