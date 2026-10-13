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
  const mock = vi.fn(async () => ({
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
});
