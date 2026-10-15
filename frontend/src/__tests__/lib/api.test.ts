// frontend/src/__tests__/lib/api.test.ts
import { describe, it, expect, vi, beforeEach } from 'vitest';

// Mock global fetch
const mockFetch = vi.fn();
const operationId = '2234e783-4822-43db-a8ab-7ebdfd44cecd';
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
    await api.conversations.list();

    expect(mockFetch).toHaveBeenCalledWith(
      expect.stringContaining('/conversations'),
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
      const result = await api.trips.parse({ text: '下周末去上海' }, operationId);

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
      await expect(api.trips.parse({ text: 'x' }, operationId)).rejects.toMatchObject({
        name: 'ApiError',
        status: 500,
      });
    });
  });

  describe('trips.create carries conversation_id', () => {
    it('serializes conversation_id into the request body', async () => {
      mockFetch.mockResolvedValueOnce({
        ok: true,
        status: 201,
        json: () =>
          Promise.resolve({
            id: 't-1',
            destination: { city: '上海', country: '中国' },
            date_range: { start_date: '2026-09-05', end_date: '2026-09-07' },
            preferences: { interests: [], budget_level: 'medium', pace: 'moderate' },
            status: 'PLANNING',
            days: [],
            conversation_id: 'c-1',
          }),
      });

      const { api } = await import('@/lib/api');
      await api.trips.create({
        destination: { city: '上海', country: '中国' },
        date_range: { start_date: '2026-09-05', end_date: '2026-09-07' },
        preferences: { interests: [], budget_level: 'medium', pace: 'moderate' },
        conversation_id: 'c-1',
      }, operationId);

      const [, init] = mockFetch.mock.calls[0];
      expect(init.credentials).toBe('include');
      expect(JSON.parse(init.body)).toMatchObject({ conversation_id: 'c-1' });
    });

    // conversation-native-ui D3：必填 conversation_id，缺失时前端发出前拦截（不产生网络请求）。
    it('rejects without calling the backend when conversation_id is missing', async () => {
      const { api } = await import('@/lib/api');

      await expect(
        api.trips.create({
          destination: { city: '上海', country: '中国' },
          date_range: { start_date: '2026-09-05', end_date: '2026-09-07' },
          preferences: { interests: [], budget_level: 'medium', pace: 'moderate' },
          conversation_id: '' as unknown as string, // 运行时缺失（如接线错误）
        }, operationId),
      ).rejects.toMatchObject({ name: 'ApiError', status: 400 });

      // 拦截发生在发出前：不应产生任何网络请求
      expect(mockFetch).not.toHaveBeenCalled();
    });
  });

  describe('conversations', () => {
    it('create POSTs to /conversations', async () => {
      mockFetch.mockResolvedValueOnce({
        ok: true,
        status: 201,
        json: () =>
          Promise.resolve({
            id: 'c-1',
            user_id: 'u-1',
            title: '新会话',
            created_at: '',
            updated_at: '',
          }),
      });
      const { api } = await import('@/lib/api');
      await api.conversations.create();
      expect(mockFetch).toHaveBeenCalledWith(
        expect.stringContaining('/conversations'),
        expect.objectContaining({ method: 'POST', credentials: 'include' }),
      );
    });

    it('sends a stable client conversation ID for a new draft', async () => {
      mockFetch.mockResolvedValueOnce({
        ok: true,
        status: 201,
        json: () => Promise.resolve({ id: 'c-1', has_user_message: false }),
      });
      const { api } = await import('@/lib/api');
      await api.conversations.create({ client_conversation_id: 'draft-id' });
      const [, init] = mockFetch.mock.calls[0];
      expect(JSON.parse(init.body)).toEqual({ client_conversation_id: 'draft-id' });
    });

    it('list GETs /conversations', async () => {
      mockFetch.mockResolvedValueOnce({
        ok: true,
        status: 200,
        json: () => Promise.resolve([]),
      });
      const { api } = await import('@/lib/api');
      await api.conversations.list();
      const [, init] = mockFetch.mock.calls[0];
      expect(init.credentials).toBe('include');
      expect(init.method ?? 'GET').toBe('GET');
    });

    it('get GETs /conversations/:id', async () => {
      mockFetch.mockResolvedValueOnce({
        ok: true,
        status: 200,
        json: () => Promise.resolve({ id: 'c-1', messages: [], trip_id: null }),
      });
      const { api } = await import('@/lib/api');
      await api.conversations.get('c-1');
      expect(mockFetch).toHaveBeenCalledWith(
        expect.stringContaining('/conversations/c-1'),
        expect.objectContaining({ credentials: 'include' }),
      );
    });

    it('append POSTs to /conversations/:id/messages', async () => {
      mockFetch.mockResolvedValueOnce({
        ok: true,
        status: 201,
        json: () => Promise.resolve({ id: 'm-1', role: 'user', content: 'hi', created_at: '' }),
      });
      const { api } = await import('@/lib/api');
      await api.conversations.append('c-1', 'user', 'hi');
      expect(mockFetch).toHaveBeenCalledWith(
        expect.stringContaining('/conversations/c-1/messages'),
        expect.objectContaining({ method: 'POST', credentials: 'include' }),
      );
      const [, init] = mockFetch.mock.calls[0];
      expect(JSON.parse(init.body)).toMatchObject({ role: 'user', content: 'hi' });
    });
  });
});
