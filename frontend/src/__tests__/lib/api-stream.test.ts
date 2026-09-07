import { describe, it, expect, vi, beforeEach } from 'vitest';
import { streamTripStatus } from '@/lib/api';

const mockFetch = vi.fn();
vi.stubGlobal('fetch', mockFetch);

function sseBody(frames: string) {
  const encoder = new TextEncoder();
  let sent = false;
  return {
    getReader() {
      return {
        read: async () => {
          if (sent) return { done: true, value: undefined };
          sent = true;
          return { done: false, value: encoder.encode(frames) };
        },
        releaseLock: () => {},
      };
    },
  };
}

describe('streamTripStatus', () => {
  beforeEach(() => {
    mockFetch.mockReset();
  });

  it('parses SSE frames, invokes onEvent per event, and sends credentials', async () => {
    const frames =
      'event: status\ndata: {"trip_id":"1","status":"PLANNING"}\n\n' +
      'event: status\ndata: {"trip_id":"1","status":"GENERATED"}\n\n';
    mockFetch.mockResolvedValueOnce({
      ok: true,
      status: 200,
      body: sseBody(frames),
      json: async () => ({}),
    });

    const statuses: string[] = [];
    await streamTripStatus('1', (event) => statuses.push(event.status));

    expect(statuses).toEqual(['PLANNING', 'GENERATED']);
    expect(mockFetch).toHaveBeenCalledWith(
      expect.stringContaining('/trips/1/stream'),
      expect.objectContaining({ credentials: 'include' }),
    );
  });

  it('throws ApiError on non-2xx response', async () => {
    mockFetch.mockResolvedValueOnce({
      ok: false,
      status: 404,
      json: async () => ({ message: 'Not found', error: 'trip_not_found' }),
    });

    await expect(streamTripStatus('bad', () => {})).rejects.toMatchObject({
      name: 'ApiError',
      status: 404,
      message: 'Not found',
    });
  });
});
