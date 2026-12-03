import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { streamTripStatus, beginAuthSession, invalidateAuthSession } from '@/lib/api';

// 原生 EventSource 在 jsdom/node 下不存在，用最小 mock 替身。
// 只需覆盖本实现用到的能力：构造时传 url + withCredentials、addEventListener('status')、onerror、close。
class MockEventSource {
  static instances: MockEventSource[] = [];
  url: string;
  withCredentials: boolean;
  onerror: (() => void) | null = null;
  private listeners: Record<string, ((e: { data: string }) => void)[]> = {};
  constructor(url: string, init?: { withCredentials?: boolean }) {
    this.url = url;
    this.withCredentials = init?.withCredentials ?? false;
    MockEventSource.instances.push(this);
  }
  addEventListener(type: string, cb: (e: { data: string }) => void) {
    (this.listeners[type] ||= []).push(cb);
  }
  close() {}
  emit(type: string, data: string) {
    this.listeners[type]?.forEach((cb) => cb({ data }));
  }
}

vi.stubGlobal('EventSource', MockEventSource as unknown as typeof EventSource);

const tick = () => new Promise((r) => setTimeout(r, 0));

function stubFetch(status: number, body: unknown = {}) {
  const mock = vi.fn<(url: string, init: RequestInit) => Promise<{
    ok: boolean; status: number; json: () => Promise<unknown>;
  }>>(async () => ({
    ok: status >= 200 && status < 300,
    status,
    json: async () => body,
  }));
  vi.stubGlobal('fetch', mock);
  return mock;
}

describe('streamTripStatus', () => {
  beforeEach(() => {
    beginAuthSession();
    MockEventSource.instances = [];
    vi.stubGlobal('EventSource', MockEventSource as unknown as typeof EventSource);
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it('does not start reconnecting streams after session invalidation', async () => {
    invalidateAuthSession();
    await streamTripStatus('1', () => {});
    expect(MockEventSource.instances).toHaveLength(0);
  });

  it('closes every stream and suppresses queued frames on session invalidation', async () => {
    const onEvent = vi.fn();
    const p = streamTripStatus('1', onEvent);
    const es = MockEventSource.instances[0];
    const close = vi.spyOn(es, 'close');
    invalidateAuthSession();
    await p;
    es.emit('status', '{"trip_id":"1","status":"GENERATED"}');
    expect(close).toHaveBeenCalledOnce();
    expect(onEvent).not.toHaveBeenCalled();
  });

  it('parses SSE status frames, invokes onEvent per event, and sends credentials', async () => {
    const statuses: string[] = [];
    const controller = new AbortController();
    const p = streamTripStatus('1', (event) => statuses.push(event.status), controller.signal);

    const es = MockEventSource.instances[0];
    expect(es.url).toContain('/trips/1/stream');
    expect(es.withCredentials).toBe(true);

    es.emit('status', '{"trip_id":"1","status":"PLANNING"}');
    es.emit('status', '{"trip_id":"1","status":"GENERATED"}');
    controller.abort();
    await p;

    expect(statuses).toEqual(['PLANNING', 'GENERATED']);
  });

  it('reads the existing planning operation when a page resumes and removes listeners at the terminal state', async () => {
    const fetchMock = stubFetch(200, { status: 'GENERATED', operation_id: 'operation' });
    fetchMock.mockResolvedValueOnce({ ok: true, status: 200, json: async () => ({ status: 'GENERATED', operation_id: 'operation' }) });
    fetchMock.mockResolvedValueOnce({ ok: true, status: 200, json: async () => ({ operation_id: 'operation', run_id: 'run', state: 'succeeded' }) });
    const controller = new AbortController();
    const status = vi.fn();
    const finished = streamTripStatus('1', status, controller.signal);
    try {
      window.dispatchEvent(new Event('online'));
      await tick();
      expect(status).toHaveBeenCalledExactlyOnceWith({ trip_id: '1', status: 'GENERATED', operation_id: 'operation', run_id: 'run', operation_state: 'succeeded' });
      await finished;
      window.dispatchEvent(new Event('online'));
      expect(fetchMock.mock.calls.map(([url, init]) => [new URL(url, 'http://localhost').pathname, init.method])).toEqual([
        ['/api/v1/trips/1', undefined], ['/api/v1/operations/operation', undefined],
      ]);
    } finally {
      controller.abort();
    }
  });

  it('does not replace the observed operation with a newer one in the same trip', async () => {
    const fetchMock = stubFetch(200, {});
    fetchMock.mockImplementation(async (url) => ({
      ok: true,
      status: 200,
      json: async () => url.endsWith('/operations/original')
        ? { operation_id: 'original', run_id: 'earlier-run', state: 'succeeded' }
        : { status: 'GENERATED', operation_id: 'newer' },
    }));
    const controller = new AbortController();
    const status = vi.fn();
    const subscription = streamTripStatus('1', status, controller.signal, undefined, {
      onActivity: vi.fn(), operationId: 'original', runId: 'earlier-run',
    });
    try {
      MockEventSource.instances[0].emit('status', JSON.stringify({
        trip_id: '1', status: 'GENERATED', operation_id: 'newer', run_id: 'newer-run',
      }));
      window.dispatchEvent(new Event('online'));
      await tick();
      expect(status).toHaveBeenCalledExactlyOnceWith(expect.objectContaining({
        operation_id: 'original', run_id: 'earlier-run', operation_state: 'succeeded',
      }));
      await subscription;
    } finally {
      controller.abort();
    }
  });

  it('delivers typed progress frames without exposing partial trip data', async () => {
    const stages: string[] = [];
    const controller = new AbortController();
    const p = streamTripStatus('1', () => {}, controller.signal, (event) => stages.push(event.stage));
    MockEventSource.instances[0].emit('progress', JSON.stringify({
      trip_id: '1', run_id: 'run', stage: 'validating', seq: 3,
      occurred_at: '2026-01-01T00:00:00Z',
    }));
    controller.abort();
    await p;
    expect(stages).toEqual(['validating']);
  });

  it('delivers valid draft snapshots while the trip is still planning', async () => {
    const onDraft = vi.fn();
    const onStatus = vi.fn();
    const finished = streamTripStatus('1', onStatus, undefined, undefined, { onActivity: vi.fn(), onDraft });
    const es = MockEventSource.instances[0];
    const draft = { trip_id: '1', run_id: 'r', seq: 1, days: [
      { day_number: 1, items: [{ name: '浅草寺', start_time: '09:00' }] },
    ] };
    es.emit('draft', JSON.stringify({ ...draft, trip_id: '2' }));
    es.emit('draft', JSON.stringify({ ...draft, days: [{ day_number: 1, items: [{}] }] }));
    es.emit('draft', JSON.stringify(draft));
    expect(onDraft).toHaveBeenCalledExactlyOnceWith(draft);
    expect(onStatus).not.toHaveBeenCalled();
    es.emit('status', '{"trip_id":"1","status":"GENERATED"}');
    await finished;
    es.emit('draft', JSON.stringify({ ...draft, seq: 2 }));
    expect(onDraft).toHaveBeenCalledOnce();
  });

  it('validates named activity frames and reports opens without changing progress callbacks', async () => {
    const onActivity = vi.fn();
    const onOpen = vi.fn();
    const controller = new AbortController();
    const p = streamTripStatus('1', () => {}, controller.signal, undefined, { onActivity, onOpen });
    const es = MockEventSource.instances[0];
    const event = { conversation_id: 'c', trip_id: '1', operation_id: 'o', run_id: 'r', activity_id: 'a', seq: 1, kind: 'tool', code: 'place_search', state: 'running', occurred_at: '2026-10-16T00:00:00Z' };
    es.emit('open', '');
    es.emit('activity', JSON.stringify(event));
    es.emit('activity', JSON.stringify({ ...event, code: 'unknown' }));
    es.emit('activity', JSON.stringify({ ...event, trip_id: 'other' }));
    expect(onActivity).toHaveBeenCalledExactlyOnceWith(event);
    expect(onOpen).toHaveBeenCalledOnce();
    controller.abort();
    await p;
    es.emit('activity', JSON.stringify(event));
    expect(onActivity).toHaveBeenCalledOnce();
  });

  it('rejects with ApiError and closes stream on fatal error (4xx)', async () => {
    const fetchMock = stubFetch(404, { message: 'not found', error: 'not_found' });

    const p = streamTripStatus('bad', () => {});
    const es = MockEventSource.instances[0];
    const closeSpy = vi.spyOn(es, 'close');

    es.onerror!();
    await expect(p).rejects.toMatchObject({ name: 'ApiError', status: 404 });

    expect(closeSpy).toHaveBeenCalled();
    expect(fetchMock).toHaveBeenCalledWith(
      expect.stringContaining('/trips/bad'),
      expect.objectContaining({ credentials: 'include' }),
    );
  });

  it('keeps connection alive on transient error (2xx) and lets EventSource reconnect', async () => {
    stubFetch(200, { id: '1', status: 'PLANNING' });

    const controller = new AbortController();
    const p = streamTripStatus('1', () => {}, controller.signal);
    const es = MockEventSource.instances[0];
    const closeSpy = vi.spyOn(es, 'close');

    es.onerror!();
    let settled = false;
    p.then(() => {
      settled = true;
    }).catch(() => {
      settled = true;
    });
    await tick();
    await tick();

    expect(settled).toBe(false);
    expect(closeSpy).not.toHaveBeenCalled();

    // 重连成功后仍能收到事件并正常收口
    es.emit('status', '{"trip_id":"1","status":"GENERATED"}');
    controller.abort();
    await p;
  });

  it('does not reject on network error (non-fatal), allows reconnect', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => {
        throw new TypeError('Failed to fetch');
      }),
    );

    const controller = new AbortController();
    const p = streamTripStatus('1', () => {}, controller.signal);
    const es = MockEventSource.instances[0];
    const closeSpy = vi.spyOn(es, 'close');

    es.onerror!();
    let settled = false;
    p.then(() => {
      settled = true;
    }).catch(() => {
      settled = true;
    });
    await tick();
    await tick();

    expect(settled).toBe(false);
    expect(closeSpy).not.toHaveBeenCalled();

    es.emit('status', '{"trip_id":"1","status":"GENERATED"}');
    controller.abort();
    await p;
  });
  it('stops after three automatic reconnects without creating or cancelling a job', async () => {
    const fetchMock = stubFetch(200, { id: '1', status: 'PLANNING' });
    const p = streamTripStatus('1', () => {});
    const result = expect(p).rejects.toMatchObject({ code: 'stream_reconnect_exhausted' });
    const es = MockEventSource.instances[0];
    const close = vi.spyOn(es, 'close');
    for (let i = 0; i < 4; i++) {
      es.onerror!();
      await tick();
    }
    await result;
    expect(close).toHaveBeenCalledOnce();
    expect(fetchMock.mock.calls.every(([, init]) => !init.method || init.method === 'GET')).toBe(true);
  });

  it('stops reconnecting after thirty seconds even when the status probe hangs', async () => {
    vi.useFakeTimers();
    vi.stubGlobal('fetch', vi.fn(() => new Promise(() => {})));
    const p = streamTripStatus('1', () => {});
    const result = expect(p).rejects.toMatchObject({ code: 'stream_reconnect_exhausted' });
    const es = MockEventSource.instances[0];
    const close = vi.spyOn(es, 'close');
    es.onerror!();
    await vi.advanceTimersByTimeAsync(30_000);
    await result;
    expect(close).toHaveBeenCalledOnce();
  });

  it('recovers persisted failure after transient progress has disappeared', async () => {
    const fetchMock = vi.fn()
      .mockResolvedValueOnce({ ok: true, status: 200, json: async () => ({ id: '1', status: 'PLANNING', operation_id: 'op' }) })
      .mockResolvedValueOnce({ ok: true, status: 200, json: async () => ({ operation_id: 'op', state: 'interrupted' }) });
    vi.stubGlobal('fetch', fetchMock);
    const onEvent = vi.fn();
    const p = streamTripStatus('1', onEvent);
    MockEventSource.instances[0].onerror!();
    await p;
    expect(onEvent).toHaveBeenCalledWith(expect.objectContaining({ trip_id: '1', failed: true }));
    expect(fetchMock.mock.calls[1][0]).toContain('/operations/op');
  });

  it.each(['open', 'status', 'progress'])('keeps the healthy stream open beyond thirty seconds after %s recovery', async (frame) => {
    vi.useFakeTimers();
    stubFetch(200, { id: '1', status: 'PLANNING' });
    const controller = new AbortController();
    const p = streamTripStatus('1', () => {}, controller.signal);
    let settled = false;
    void p.then(() => { settled = true; }, () => { settled = true; });
    const es = MockEventSource.instances[0];
    const close = vi.spyOn(es, 'close');
    es.onerror!();
    await vi.advanceTimersByTimeAsync(1_000);
    es.emit(frame, frame === 'progress'
      ? JSON.stringify({ trip_id: '1', run_id: 'run', seq: 1, stage: 'generating', occurred_at: '' })
      : JSON.stringify({ trip_id: '1', status: 'PLANNING' }));
    await vi.advanceTimersByTimeAsync(35_000);
    expect(close).not.toHaveBeenCalled();
    expect(settled).toBe(false);
    controller.abort();
    await p;
  });

  it.each([
    ['trip', 'terminal'], ['trip', 'abort'], ['trip', 'budget'], ['trip', 'auth'],
    ['operation', 'terminal'], ['operation', 'abort'], ['operation', 'budget'], ['operation', 'auth'],
  ] as const)('aborts the pending %s probe on %s finish', async (probe, reason) => {
      beginAuthSession();
      vi.useFakeTimers();
      let resolveProbe!: (value: unknown) => void;
      let probeSignal: AbortSignal | undefined;
      const fetchMock = vi.fn((_url: string, init: RequestInit) => {
        if (probe === 'operation' && fetchMock.mock.calls.length === 1) {
          return Promise.resolve({ ok: true, status: 200, json: async () => ({ id: '1', status: 'PLANNING', operation_id: 'op' }) });
        }
        probeSignal = init.signal as AbortSignal;
        return new Promise((resolve) => { resolveProbe = resolve; });
      });
      vi.stubGlobal('fetch', fetchMock);
      const onEvent = vi.fn();
      const controller = new AbortController();
      const p = streamTripStatus('1', onEvent, controller.signal);
      const finished = p.catch(() => {});
      const es = MockEventSource.instances.at(-1)!;
      es.onerror!();
      await vi.advanceTimersByTimeAsync(0);
      expect(probeSignal).toBeDefined();
      if (reason === 'terminal') es.emit('status', '{"trip_id":"1","status":"GENERATED"}');
      if (reason === 'abort') controller.abort();
      if (reason === 'auth') invalidateAuthSession();
      if (reason === 'budget') await vi.advanceTimersByTimeAsync(30_000);
      await finished;
      expect(probeSignal!.aborted, reason).toBe(true);
      const eventsAtFinish = onEvent.mock.calls.length;
      resolveProbe({ ok: true, status: 200, json: async () => probe === 'trip'
        ? { id: '1', status: 'GENERATED' }
        : { operation_id: 'op', state: 'failed' } });
      await vi.advanceTimersByTimeAsync(0);
      expect(onEvent).toHaveBeenCalledTimes(eventsAtFinish);
      vi.useRealTimers();
  });

  it('keeps GENERATED active partial revisions open until their operation succeeds', async () => {
    const onEvent = vi.fn();
    const controller = new AbortController();
    const p = streamTripStatus('1', onEvent, controller.signal);
    const es = MockEventSource.instances[0];
    const close = vi.spyOn(es, 'close');
    es.emit('status', JSON.stringify({ trip_id: '1', status: 'GENERATED', operation_state: 'running', operation_id: 'op', run_id: 'run' }));
    expect(close).not.toHaveBeenCalled();
    es.emit('status', JSON.stringify({ trip_id: '1', status: 'GENERATED', operation_state: 'succeeded', operation_id: 'op', run_id: 'run' }));
    await p;
    expect(onEvent).toHaveBeenCalledTimes(2);
  });

  it('queries the operation before treating a published trip as a recovered success', async () => {
    const fetchMock = vi.fn()
      .mockResolvedValueOnce({ ok: true, status: 200, json: async () => ({ id: '1', status: 'GENERATED', operation_id: 'op', run_id: 'run' }) })
      .mockResolvedValueOnce({ ok: true, status: 200, json: async () => ({ operation_id: 'op', state: 'running', run_id: 'run' }) });
    vi.stubGlobal('fetch', fetchMock);
    const controller = new AbortController();
    const onEvent = vi.fn();
    const p = streamTripStatus('1', onEvent, controller.signal);
    const es = MockEventSource.instances[0];
    const close = vi.spyOn(es, 'close');
    es.onerror!();
    await tick(); await tick();
    expect(fetchMock.mock.calls[1][0]).toContain('/operations/op');
    expect(close).not.toHaveBeenCalled();
    expect(onEvent).not.toHaveBeenCalled();
    controller.abort(); await p;
  });

});
