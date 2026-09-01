import { describe, it, expect, vi, beforeEach } from 'vitest';
import { api } from '@/lib/api';
import { createRequirementAdapter } from '@/lib/assistant/requirement-adapter';
import type { ParsedRequirement } from '@/types';

vi.mock('@/lib/api', () => ({
  api: { trips: { parse: vi.fn() } },
}));

const parseMock = api.trips.parse as ReturnType<typeof vi.fn>;

function userMessage(text: string) {
  return {
    role: 'user',
    content: [{ type: 'text', text }],
  } as unknown as Parameters<ReturnType<typeof createRequirementAdapter>['run']>[0]['messages'][number];
}

const complete: ParsedRequirement = {
  destination: { city: '上海', country: '中国' },
  date_range: { start_date: '2026-09-05', end_date: '2026-09-07' },
  preferences: { interests: [], budget_level: 'medium', pace: 'moderate' },
  travelers: [],
  constraints: [],
  must_visit: [],
  missing_required: [],
};

describe('requirement-adapter', () => {
  beforeEach(() => {
    parseMock.mockReset();
  });

  it('parses the last user message and surfaces the result via onParsed (single turn)', async () => {
    parseMock.mockResolvedValueOnce(complete);
    const onParsed = vi.fn();
    const onError = vi.fn();
    const adapter = createRequirementAdapter({ onParsed, onError });

    const yielded: unknown[] = [];
    const gen = adapter.run({
      messages: [userMessage('下周末带娃去上海玩两天')],
    } as never) as unknown as AsyncGenerator<{ content: unknown[] }>;
    for await (const part of gen) {
      yielded.push(part);
    }

    expect(parseMock).toHaveBeenCalledWith({ text: '下周末带娃去上海玩两天' });
    expect(onParsed).toHaveBeenCalledWith(complete);
    expect(onError).not.toHaveBeenCalled();
    expect(yielded).toHaveLength(1);
    expect((yielded[0] as { content: unknown[] }).content[0]).toMatchObject({ type: 'text' });
  });

  it('surfaces failures via onError and still yields an assistant message', async () => {
    parseMock.mockRejectedValueOnce(new Error('boom'));
    const onParsed = vi.fn();
    const onError = vi.fn();
    const adapter = createRequirementAdapter({ onParsed, onError });

    const yielded: unknown[] = [];
    const gen = adapter.run({
      messages: [userMessage('???')],
    } as never) as unknown as AsyncGenerator<{ content: unknown[] }>;
    for await (const part of gen) {
      yielded.push(part);
    }

    expect(onError).toHaveBeenCalled();
    expect(onParsed).not.toHaveBeenCalled();
    expect(yielded).toHaveLength(1);
  });
});
