import { beforeEach, describe, expect, it, vi } from 'vitest';
import { api } from '@/lib/api';
import { createRequirementAdapter, getMissingTokens } from '@/lib/assistant/requirement-adapter';
import { ApiError } from '@/types';
import type { ConversationTurn, ParsedRequirement } from '@/types';

vi.mock('@/lib/api', () => ({ api: { conversations: { turn: vi.fn() }, operations: { get: vi.fn(), cancel: vi.fn() } } }));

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
  beforeEach(() => {
    vi.resetAllMocks();
    localStorage.clear();
    vi.mocked(api.operations.get).mockRejectedValue(new ApiError('missing', 404, 'not_found'));
  });

  it('does not admit a dequeued message after a stop epoch changed', async () => {
    let resolveConversation!: (id: string) => void;
    let epoch = 'before-stop';
    localStorage.setItem('tripilot:active-operation:conversation-1', 'queued-id');
    localStorage.setItem('tripilot:cancel:conversation-1', 'queued-id');
    const adapter = createRequirementAdapter({
      getConversationId: () => new Promise((resolve) => { resolveConversation = resolve; }),
      submission: () => ({ operationId: 'queued-id', epoch: 'before-stop' }),
      epoch: () => epoch,
      onTurn: vi.fn(), onError: vi.fn(),
    });
    const result = (adapter.run({ messages: [] } as never) as AsyncGenerator).next();
    epoch = 'after-stop';
    resolveConversation('conversation-1');
    await expect(result).resolves.toEqual({ done: true, value: undefined });
    expect(api.conversations.turn).not.toHaveBeenCalled();
    expect(localStorage.getItem('tripilot:active-operation:conversation-1')).toBeNull();
    expect(localStorage.getItem('tripilot:cancel:conversation-1')).toBeNull();
  });

  it('does not release a newer tab operation when an old response arrives', async () => {
    vi.mocked(api.conversations.turn).mockImplementation(async () => {
      localStorage.setItem('tripilot:active-operation:conversation-1', 'newer-operation');
      return turn;
    });
    await run('东京');
    expect(localStorage.getItem('tripilot:active-operation:conversation-1')).toBe('newer-operation');
    localStorage.clear();
  });

  it('silently ends the UI and suppresses a late response without cancelling on page detach', async () => {
    let complete!: (value: ConversationTurn) => void;
    vi.mocked(api.conversations.turn).mockImplementation(() => new Promise((resolve) => { complete = resolve; }));
    vi.mocked(api.operations.cancel).mockResolvedValue({ operation_id: 'op', state: 'cancelled' });
    const controller = new AbortController();
    const handlers = { getConversationId: () => 'conversation-1', onTurn: vi.fn(), onError: vi.fn() };
    const stream = createRequirementAdapter(handlers).run({
      messages: [{ role: 'user', content: [{ type: 'text', text: '东京' }] }],
      abortSignal: controller.signal,
    } as never) as AsyncGenerator;
    const result = stream.next();
    await vi.waitFor(() => expect(api.conversations.turn).toHaveBeenCalledOnce());
    controller.abort();
    await expect(result).resolves.toEqual({ value: undefined, done: true });
    complete(turn);
    await Promise.resolve();
    expect(handlers.onTurn).not.toHaveBeenCalled();
    expect(handlers.onError).not.toHaveBeenCalled();
    expect(api.operations.cancel).not.toHaveBeenCalled();
  });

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

  it('uses a new ID when the user resubmits a definitely failed turn', async () => {
    vi.mocked(api.conversations.turn)
      .mockRejectedValueOnce(new ApiError('failed', 503, 'queue_unavailable'))
      .mockResolvedValueOnce(turn);
    const adapter = createRequirementAdapter({
      getConversationId: () => 'conversation-1', onTurn: vi.fn(), onError: vi.fn(),
    });
    const args = { messages: [{ role: 'user', content: [{ type: 'text', text: '去东京' }] }] } as never;
    await (adapter.run(args) as AsyncGenerator).next();
    await (adapter.run(args) as AsyncGenerator).next();
    expect(vi.mocked(api.conversations.turn).mock.calls[0][1]).not.toBe(
      vi.mocked(api.conversations.turn).mock.calls[1][1],
    );
  });

  it.each([
    'operation_timeout', 'planning_failed', 'operation_interrupted', 'queue_unavailable',
    'model_unavailable', 'model_quota_unavailable', 'rate_limit_unavailable', 'external_capacity_unavailable',
  ])('starts a fresh turn on the first manual retry after definite backend failure %s', async (code) => {
    vi.mocked(api.conversations.turn).mockRejectedValueOnce(new ApiError('failed', 503, code)).mockResolvedValueOnce(turn);
    vi.mocked(api.operations.get).mockResolvedValue({ operation_id: 'old-operation', state: code === 'operation_timeout' ? 'timed_out' : 'failed' });
    const onTurn = vi.fn();
    const handlers = { getConversationId: () => 'conversation-1', onTurn, onError: vi.fn(), pendingTurn: { current: null } };
    const args = { messages: [{ role: 'user', content: [{ type: 'text', text: '去东京' }] }] } as never;
    await (createRequirementAdapter(handlers).run(args) as AsyncGenerator).next();
    expect(api.conversations.turn).toHaveBeenCalledOnce();
    await (createRequirementAdapter(handlers).run(args) as AsyncGenerator).next();
    expect(onTurn).toHaveBeenCalledWith(turn);
    expect(api.conversations.turn).toHaveBeenCalledTimes(2);
    expect(vi.mocked(api.conversations.turn).mock.calls[1][1]).not.toBe(vi.mocked(api.conversations.turn).mock.calls[0][1]);
    expect(api.operations.get).not.toHaveBeenCalled();
  });

  it.each(['admission_unavailable', 'unknown', 'http_overloaded', 'unrecognized_failure'])('retains the original turn and reads before manual retry after ambiguous 503 %s', async (code) => {
    vi.mocked(api.conversations.turn).mockRejectedValueOnce(new ApiError('unknown outcome', 503, code)).mockResolvedValueOnce(turn);
    vi.mocked(api.operations.get).mockResolvedValue({ operation_id: 'original-operation', state: 'succeeded' });
    const handlers = { getConversationId: () => 'conversation-1', onTurn: vi.fn(), onError: vi.fn(), pendingTurn: { current: null } };
    const args = { messages: [{ role: 'user', content: [{ type: 'text', text: '去东京' }] }] } as never;
    await (createRequirementAdapter(handlers).run(args) as AsyncGenerator).next();
    expect(api.conversations.turn).toHaveBeenCalledOnce();
    await (createRequirementAdapter(handlers).run(args) as AsyncGenerator).next();
    const originalId = vi.mocked(api.conversations.turn).mock.calls[0][1];
    expect(api.operations.get).toHaveBeenCalledWith(originalId);
    expect(vi.mocked(api.conversations.turn).mock.calls[1][1]).toBe(originalId);
    expect(vi.mocked(api.operations.get).mock.invocationCallOrder[0]).toBeLessThan(vi.mocked(api.conversations.turn).mock.invocationCallOrder[1]);
  });

  it('reads an ambiguous operation before replaying its original ID', async () => {
    vi.mocked(api.conversations.turn).mockRejectedValueOnce(new TypeError('lost')).mockResolvedValueOnce(turn);
    vi.mocked(api.operations.get).mockResolvedValue({ operation_id: 'op', state: 'succeeded' });
    await run('去东京');
    const messageId = vi.mocked(api.conversations.turn).mock.calls[0][1];
    expect(api.operations.get).toHaveBeenCalledWith(messageId);
    expect(vi.mocked(api.operations.get).mock.invocationCallOrder[0]).toBeLessThan(
      vi.mocked(api.conversations.turn).mock.invocationCallOrder[1],
    );
  });

  it.each(['queued', 'running'] as const)('replays the cached accepted turn while its original generation is %s', async (state) => {
    const accepted = { ...turn, trip: { id: 'trip-original', operation_id: 'op', run_id: 'run-original', status: 'PLANNING' } } as ConversationTurn;
    vi.mocked(api.conversations.turn).mockRejectedValueOnce(new TypeError('lost response')).mockResolvedValueOnce(accepted);
    vi.mocked(api.operations.get).mockResolvedValue({ operation_id: 'op', state, trip_id: 'trip-original', run_id: 'run-original' });
    const result = await run('去东京');
    expect(result.onTurn).toHaveBeenCalledWith(accepted);
    expect(vi.mocked(api.conversations.turn).mock.calls[1]).toEqual(vi.mocked(api.conversations.turn).mock.calls[0]);
    expect(api.conversations.turn).toHaveBeenCalledTimes(2);
    expect(result.onError).not.toHaveBeenCalled();
  });

  it('does not resubmit an operation whose recovered state is still reserved', async () => {
    vi.mocked(api.conversations.turn).mockRejectedValueOnce(new TypeError('lost'));
    vi.mocked(api.operations.get).mockResolvedValue({ operation_id: 'op', state: 'reserved' });
    const result = await run('去东京');
    expect(api.conversations.turn).toHaveBeenCalledOnce();
    expect(result.chunks[0].content[0].text).toContain('处理中');
  });

  it('checks a pending unknown outcome without mutating while it is still reserved', async () => {
    vi.mocked(api.conversations.turn).mockRejectedValueOnce(new ApiError('unknown', 503, 'admission_unavailable'));
    vi.mocked(api.operations.get).mockResolvedValue({ operation_id: 'op', state: 'reserved' });
    const adapter = createRequirementAdapter({ getConversationId: () => 'conversation-1', onTurn: vi.fn(), onError: vi.fn() });
    const args = { messages: [{ role: 'user', content: [{ type: 'text', text: '去东京' }] }] } as never;
    await (adapter.run(args) as AsyncGenerator).next();
    await (adapter.run(args) as AsyncGenerator).next();
    expect(api.conversations.turn).toHaveBeenCalledOnce();
    expect(api.operations.get).toHaveBeenCalledWith(vi.mocked(api.conversations.turn).mock.calls[0][1]);
  });

  it('preserves an unknown admission outcome across explicit resubmission', async () => {
    vi.mocked(api.conversations.turn).mockRejectedValueOnce(new ApiError('unknown', 503, 'admission_unavailable')).mockResolvedValueOnce(turn);
    const pendingTurn = { current: null };
    const handlers = { getConversationId: () => 'conversation-1', onTurn: vi.fn(), onError: vi.fn(), pendingTurn };
    const args = { messages: [{ role: 'user', content: [{ type: 'text', text: '去东京' }] }] } as never;
    await (createRequirementAdapter(handlers).run(args) as AsyncGenerator).next();
    await (createRequirementAdapter(handlers).run(args) as AsyncGenerator).next();
    expect(vi.mocked(api.conversations.turn).mock.calls[0][1]).toBe(vi.mocked(api.conversations.turn).mock.calls[1][1]);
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
