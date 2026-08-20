// frontend/src/__tests__/lib/api.test.ts
import { describe, it, expect, vi, beforeEach } from 'vitest';

// Mock global fetch
const mockFetch = vi.fn();
vi.stubGlobal('fetch', mockFetch);

describe('api client', () => {
  beforeEach(() => {
    mockFetch.mockReset();
  });

  it('sends credentials: include on every request', async () => {
    mockFetch.mockResolvedValueOnce({
      ok: true,
      status: 200,
      json: () => Promise.resolve([{ id: '1', destination: { city: 'Tokyo' } }]),
    });

    // Dynamic import to use the mocked fetch
    const { api } = await import('@/lib/api');
    await api.trips.list();

    expect(mockFetch).toHaveBeenCalledWith(
      expect.stringContaining('/trips'),
      expect.objectContaining({ credentials: 'include' }),
    );
  });

  it('throws ApiError on non-2xx response', async () => {
    mockFetch.mockResolvedValueOnce({
      ok: false,
      status: 404,
      json: () => Promise.resolve({ message: 'Not found', error: 'trip_not_found' }),
    });

    const { api } = await import('@/lib/api');
    await expect(api.trips.get('bad-id')).rejects.toMatchObject({
      name: 'ApiError',
      status: 404,
      message: 'Not found',
    });
  });
});
