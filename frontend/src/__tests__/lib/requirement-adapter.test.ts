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
  intent: 'planning',
};

const inquiry: ParsedRequirement = {
  destination: null,
  date_range: null,
  preferences: { interests: [], budget_level: 'medium', pace: 'moderate' },
  travelers: [],
  constraints: [],
  must_visit: [],
  missing_required: ['destination', 'date_range'],
  intent: 'inquiry',
};

const offTopic: ParsedRequirement = {
  destination: null,
  date_range: null,
  preferences: { interests: [], budget_level: 'medium', pace: 'moderate' },
  travelers: [],
  constraints: [],
  must_visit: [],
  missing_required: ['destination', 'date_range'],
  intent: 'off_topic',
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

  it('yields the planning confirmation for planning intent', async () => {
    parseMock.mockResolvedValueOnce(complete);
    const onParsed = vi.fn();
    const adapter = createRequirementAdapter({ onParsed, onError: vi.fn() });

    const yielded = await collect(adapter, userMessage('下周末去上海'));

    expect(textOf(yielded)).toContain('已为你解析需求');
  });

  it('guides an inquiry intent toward planning instead of claiming a parse', async () => {
    parseMock.mockResolvedValueOnce(inquiry);
    const onParsed = vi.fn();
    const adapter = createRequirementAdapter({ onParsed, onError: vi.fn() });

    const yielded = await collect(adapter, userMessage('上海有什么好玩的'));

    const text = textOf(yielded);
    expect(text).toContain('排一段行程');
    expect(text).not.toContain('已为你解析需求');
  });

  it('soft-guides a first off_topic and escalates after two consecutive', async () => {
    parseMock.mockResolvedValue(offTopic);
    const onParsed = vi.fn();
    let streak = 0;
    const adapter = createRequirementAdapter({
      onParsed,
      onError: vi.fn(),
      getOffTopicStreak: () => streak,
    });

    streak = 0;
    const first = await collect(adapter, userMessage('帮我写代码'));
    expect(textOf(first)).toContain('我专注旅行规划');

    streak = 2;
    const second = await collect(adapter, userMessage('再帮我写个脚本'));
    const secondText = textOf(second);
    expect(secondText).toContain('只处理与出行、行程相关的问题');
    expect(secondText).not.toContain('已为你解析需求');
  });
});

function textOf(yielded: unknown[]): string {
  return ((yielded[0] as { content: unknown[] }).content[0] as { text: string }).text;
}

async function collect(
  adapter: ReturnType<typeof createRequirementAdapter>,
  message: ReturnType<typeof userMessage>,
): Promise<unknown[]> {
  const yielded: unknown[] = [];
  const gen = adapter.run({
    messages: [message],
  } as never) as unknown as AsyncGenerator<{ content: unknown[] }>;
  for await (const part of gen) {
    yielded.push(part);
  }
  return yielded;
}
