import { describe, it, expect, vi, beforeEach } from 'vitest';
import { streamTripStatus } from '@/lib/api';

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

describe('streamTripStatus', () => {
  beforeEach(() => {
    MockEventSource.instances = [];
  });

  it('parses SSE status frames, invokes onEvent per event, and sends credentials', async () => {
    const statuses: string[] = [];
    const controller = new AbortController();
    const p = streamTripStatus(
      '1',
      (event) => statuses.push(event.status),
      controller.signal,
    );

    const es = MockEventSource.instances[0];
    expect(es.url).toContain('/trips/1/stream');
    expect(es.withCredentials).toBe(true);

    es.emit('status', '{"trip_id":"1","status":"PLANNING"}');
    es.emit('status', '{"trip_id":"1","status":"GENERATED"}');
    controller.abort();
    await p;

    expect(statuses).toEqual(['PLANNING', 'GENERATED']);
  });

  it('rejects with ApiError on stream error and prevents silent retry', async () => {
    const p = streamTripStatus('bad', () => {});
    const es = MockEventSource.instances[0];
    es.onerror!();

    await expect(p).rejects.toMatchObject({
      name: 'ApiError',
      status: 0,
      message: '行程状态流连接失败',
    });
  });
});
