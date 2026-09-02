import { describe, it, expect, vi, beforeEach } from 'vitest';
import { api } from '@/lib/api';
import { createRequirementAdapter, getMissingTokens } from '@/lib/assistant/requirement-adapter';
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

function full(overrides: Partial<ParsedRequirement> = {}): ParsedRequirement {
  return {
    destination: { city: '上海', country: '中国' },
    date_range: { start_date: '2026-09-05', end_date: '2026-09-07' },
    preferences: { interests: [], budget_level: 'medium', pace: 'moderate' },
    travelers: [],
    constraints: [],
    must_visit: [],
    missing_required: [],
    intent: 'planning',
    action: 'supplement',
    ...overrides,
  };
}

const complete = full();
const completeConfirm = full({ action: 'confirm' });
const incomplete = full({
  destination: null,
  date_range: null,
  missing_required: ['destination', 'date_range'],
});
const incompleteConfirm = full({
  destination: null,
  date_range: null,
  missing_required: ['destination', 'date_range'],
  action: 'confirm',
});
const inquiry = full({
  destination: null,
  date_range: null,
  missing_required: ['destination', 'date_range'],
  intent: 'inquiry',
});
const offTopic = full({
  destination: null,
  date_range: null,
  missing_required: ['destination', 'date_range'],
  intent: 'off_topic',
});

describe('requirement-adapter', () => {
  beforeEach(() => {
    parseMock.mockReset();
  });

  it('parses the last user message and surfaces the result via onParsed (single turn)', async () => {
    parseMock.mockResolvedValueOnce(complete);
    const onParsed = vi.fn();
    const adapter = createRequirementAdapter({ onParsed, onError: vi.fn() });

    const yielded = await collect(adapter, userMessage('下周末带娃去上海玩两天'));

    expect(parseMock).toHaveBeenCalledWith({ text: '下周末带娃去上海玩两天', history: null });
    expect(onParsed).toHaveBeenCalledWith(complete);
    expect(yielded).toHaveLength(1);
  });

  it('passes the accumulated history when getHistory is provided', async () => {
    parseMock.mockResolvedValueOnce(complete);
    const onParsed = vi.fn();
    const history = full({ destination: { city: '成都', country: '中国' } });
    const adapter = createRequirementAdapter({
      onParsed,
      onError: vi.fn(),
      getHistory: () => history,
    });

    await collect(adapter, userMessage('预算 6000'));

    expect(parseMock).toHaveBeenCalledWith({ text: '预算 6000', history });
  });

  it('surfaces failures via onError and still yields an assistant message', async () => {
    parseMock.mockRejectedValueOnce(new Error('boom'));
    const onParsed = vi.fn();
    const onError = vi.fn();
    const adapter = createRequirementAdapter({ onParsed, onError });

    const yielded = await collect(adapter, userMessage('???'));

    expect(onError).toHaveBeenCalled();
    expect(onParsed).not.toHaveBeenCalled();
    expect(yielded).toHaveLength(1);
  });

  it('asks for the missing slots when the requirement is incomplete (multi-turn)', async () => {
    parseMock.mockResolvedValueOnce(incomplete);
    const adapter = createRequirementAdapter({ onParsed: vi.fn(), onError: vi.fn() });

    const yielded = await collect(adapter, userMessage('想去海边'));

    expect(textOf(yielded)).toContain('还差这些信息');
  });

  it('confirms a complete requirement with a natural-language summary', async () => {
    parseMock.mockResolvedValueOnce(complete);
    const adapter = createRequirementAdapter({ onParsed: vi.fn(), onError: vi.fn() });

    const yielded = await collect(adapter, userMessage('下周末去上海'));
    const text = textOf(yielded);

    expect(text).toContain('帮你确认一下');
    expect(text).toContain('上海');
  });

  it('triggers onConfirmRequested on a complete confirm action instead of a plain summary', async () => {
    parseMock.mockResolvedValueOnce(completeConfirm);
    const onConfirmRequested = vi.fn().mockResolvedValueOnce({ id: 'trip-1' });
    const adapter = createRequirementAdapter({
      onParsed: vi.fn(),
      onError: vi.fn(),
      onConfirmRequested,
    });

    const yielded = await collect(adapter, userMessage('可以生成了'));

    expect(onConfirmRequested).toHaveBeenCalledWith(completeConfirm);
    expect(textOf(yielded)).toContain('行程已生成');
  });

  it('does not trigger confirm when the requirement is still incomplete', async () => {
    parseMock.mockResolvedValueOnce(incompleteConfirm);
    const onConfirmRequested = vi.fn();
    const adapter = createRequirementAdapter({
      onParsed: vi.fn(),
      onError: vi.fn(),
      onConfirmRequested,
    });

    await collect(adapter, userMessage('没问题'));

    expect(onConfirmRequested).not.toHaveBeenCalled();
  });

  it('guides an inquiry intent toward planning', async () => {
    parseMock.mockResolvedValueOnce(inquiry);
    const adapter = createRequirementAdapter({ onParsed: vi.fn(), onError: vi.fn() });

    const yielded = await collect(adapter, userMessage('上海有什么好玩的'));
    const text = textOf(yielded);

    expect(text).toContain('排一段行程');
    expect(text).not.toContain('帮你确认一下');
  });

  it('soft-guides a first off_topic and escalates after two consecutive', async () => {
    parseMock.mockResolvedValue(offTopic);
    let streak = 0;
    const adapter = createRequirementAdapter({
      onParsed: vi.fn(),
      onError: vi.fn(),
      getOffTopicStreak: () => streak,
    });

    streak = 0;
    expect(textOf(await collect(adapter, userMessage('帮我写代码')))).toContain('我专注旅行规划');

    streak = 2;
    const second = textOf(await collect(adapter, userMessage('再帮我写个脚本')));
    expect(second).toContain('只处理与出行、行程相关的问题');
  });
});

describe('getMissingTokens', () => {
  it('derives missing slots from current field values, not the snapshot', () => {
    expect(getMissingTokens(incomplete)).toEqual(['destination', 'date_range']);
    expect(getMissingTokens(complete)).toEqual([]);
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
