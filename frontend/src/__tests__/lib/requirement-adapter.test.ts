import { beforeEach, describe, expect, it, vi } from 'vitest';
import { api } from '@/lib/api';
import { createRequirementAdapter, getMissingTokens } from '@/lib/assistant/requirement-adapter';
import { ApiError } from '@/types';
import type { ConversationTurn, ParsedRequirement } from '@/types';

vi.mock('@/lib/api', () => ({ api: { conversations: { turn: vi.fn() } } }));

const parsed: ParsedRequirement = {
  destination: { city: '东京', country: '日本' },
  date_range: { start_date: '2026-10-01', end_date: '2026-10-05' },
  preferences: { interests: [], budget_level: 'medium', pace: 'moderate' },
  travelers: [], constraints: [], must_visit: [], missing_required: [],
  intent: 'planning', action: 'supplement',
};
const turn = {
  parsed,
  assistant_message: { id: 'a', role: 'assistant', content: '已记录', created_at: '' },
  user_message: { id: 'u', role: 'user', content: '去东京', created_at: '' },
  trip: null,
} satisfies ConversationTurn;

async function run(text: string, id: string | null = 'conversation-1') {
  const onTurn = vi.fn();
  const onError = vi.fn();
  const adapter = createRequirementAdapter({ getConversationId: () => id, onTurn, onError });
  const chunks = [];
  const stream = adapter.run({
    messages: [{ role: 'user', content: [{ type: 'text', text }] }],
  } as never) as AsyncGenerator<{ content: Array<{ type: string; text: string }> }>;
  for await (const chunk of stream) chunks.push(chunk);
  return { chunks, onTurn, onError };
}

describe('conversation-aware requirement adapter', () => {
  beforeEach(() => vi.clearAllMocks());

  it('sends only conversation ID, stable turn ID, and latest text; never sends history', async () => {
    vi.mocked(api.conversations.turn).mockResolvedValue(turn);
    const result = await run('去东京');
    expect(api.conversations.turn).toHaveBeenCalledOnce();
    const [id, messageId, text] = vi.mocked(api.conversations.turn).mock.calls[0];
    expect(id).toBe('conversation-1');
    expect(messageId).toMatch(/^[0-9a-f-]{36}$/);
    expect(text).toBe('去东京');
    expect(result.onTurn).toHaveBeenCalledWith(turn);
    expect(result.chunks[0].content).toEqual([{ type: 'text', text: '已记录' }]);
  });

  it('does not submit without a ready conversation', async () => {
    const result = await run('去东京', null);
    expect(api.conversations.turn).not.toHaveBeenCalled();
    expect(result.onError).toHaveBeenCalledOnce();
  });

  it.each([
    [403, 'untrusted_origin', '管理员'],
    [429, 'rate_limit_exceeded', '等待 60 秒'],
    [429, 'model_quota_exceeded', new Date('2026-10-14T00:00:00+00:00').toLocaleString()],
    [503, 'model_unavailable', '服务暂不可用'],
  ])('renders actionable %s %s refusal without retry', async (status, code, expected) => {
    vi.mocked(api.conversations.turn).mockRejectedValue(new ApiError('refused', Number(status), String(code), '2026-10-14T00:00:00+00:00', 60));
    const result = await run('去东京');
    expect(result.chunks[0].content[0].text).toContain(expected);
    expect(api.conversations.turn).toHaveBeenCalledOnce();
    expect(result.onTurn).not.toHaveBeenCalled();
  });

  it('reports a failed server turn', async () => {
    vi.mocked(api.conversations.turn).mockRejectedValue(new Error('offline'));
    const result = await run('去东京');
    expect(result.onError).toHaveBeenCalledOnce();
  });

  it('reuses the same message ID after an ambiguous network failure', async () => {
    vi.mocked(api.conversations.turn)
      .mockRejectedValueOnce(new TypeError('network failed'))
      .mockResolvedValueOnce(turn);
    const result = await run('去东京');
    expect(result.onTurn).toHaveBeenCalledOnce();
    expect(api.conversations.turn).toHaveBeenCalledTimes(2);
    expect(vi.mocked(api.conversations.turn).mock.calls[0]).toEqual(
      vi.mocked(api.conversations.turn).mock.calls[1],
    );
  });

  it('reuses the pending ID when the user resubmits an identical failed turn', async () => {
    vi.mocked(api.conversations.turn)
      .mockRejectedValueOnce(new Error('server error'))
      .mockResolvedValueOnce(turn);
    const adapter = createRequirementAdapter({
      getConversationId: () => 'conversation-1', onTurn: vi.fn(), onError: vi.fn(),
    });
    const args = { messages: [{ role: 'user', content: [{ type: 'text', text: '去东京' }] }] } as never;
    await (adapter.run(args) as AsyncGenerator).next();
    await (adapter.run(args) as AsyncGenerator).next();
    expect(vi.mocked(api.conversations.turn).mock.calls[0]).toEqual(
      vi.mocked(api.conversations.turn).mock.calls[1],
    );
  });
});

describe('getMissingTokens', () => {
  it('derives missing fields from current values', () => {
    expect(getMissingTokens(parsed)).toEqual([]);
    expect(getMissingTokens({ ...parsed, destination: null, date_range: null })).toEqual([
      'destination.city', 'date_range',
    ]);
  });
});
