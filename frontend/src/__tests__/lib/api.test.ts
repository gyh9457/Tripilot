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

  describe('trips.parse', () => {
    it('POSTs to /trips/parse with credentials and returns ParsedRequirement', async () => {
      mockFetch.mockResolvedValueOnce({
        ok: true,
        status: 200,
        json: () =>
          Promise.resolve({
            destination: { city: '上海', country: '中国' },
            date_range: { start_date: '2026-09-05', end_date: '2026-09-07' },
            preferences: { interests: ['美食'], budget_level: 'medium', pace: 'moderate' },
            travelers: [],
            constraints: [],
            must_visit: [],
            missing_required: [],
          }),
      });

      const { api } = await import('@/lib/api');
      const result = await api.trips.parse({ text: '下周末去上海' });

      expect(mockFetch).toHaveBeenCalledWith(
        expect.stringContaining('/trips/parse'),
        expect.objectContaining({ method: 'POST', credentials: 'include' }),
      );
      expect(result.missing_required).toEqual([]);
    });

    it('throws ApiError when parse request fails', async () => {
      mockFetch.mockResolvedValueOnce({
        ok: false,
        status: 500,
        json: () => Promise.resolve({ message: 'server error', error: 'internal' }),
      });

      const { api } = await import('@/lib/api');
      await expect(api.trips.parse({ text: 'x' })).rejects.toMatchObject({
        name: 'ApiError',
        status: 500,
      });
    });
  });
});
