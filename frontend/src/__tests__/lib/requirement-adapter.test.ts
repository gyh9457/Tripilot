import { describe, it, expect, vi, beforeEach } from 'vitest';
import { api } from '@/lib/api';
import { createRequirementAdapter, getMissingTokens } from '@/lib/assistant/requirement-adapter';
import { ApiError, type ParsedRequirement } from '@/types';

vi.mock('@/lib/api', () => ({
  api: { trips: { parse: vi.fn() }, conversations: { append: vi.fn() } },
}));

const parseMock = api.trips.parse as ReturnType<typeof vi.fn>;
const appendMock = api.conversations.append as ReturnType<typeof vi.fn>;

function userMessage(text: string) {
  return {
    role: 'user',
    content: [{ type: 'text', text }],
  } as unknown as Parameters<
    ReturnType<typeof createRequirementAdapter>['run']
  >[0]['messages'][number];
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
    appendMock.mockReset();
    appendMock.mockResolvedValue({ id: 'm', role: 'user', content: '', created_at: '' });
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

  it('asks for the missing slots as a numbered list when the requirement is incomplete (multi-turn)', async () => {
    parseMock.mockResolvedValueOnce(incomplete);
    const adapter = createRequirementAdapter({ onParsed: vi.fn(), onError: vi.fn() });

    const text = textOf(await collect(adapter, userMessage('想去海边')));

    // conversation-flow-ui D3：待补信息以编号列表追问，不再是「还差这些信息」整段散文
    expect(text).toContain('1. 想去哪个城市？');
    expect(text).toContain('2. 打算什么时候出发、玩几天？');
  });

  it('keeps clarifying optional slots as a numbered list once required ones are filled', async () => {
    parseMock.mockResolvedValueOnce(complete); // travelers / interests 仍为空
    const adapter = createRequirementAdapter({ onParsed: vi.fn(), onError: vi.fn() });

    const text = textOf(await collect(adapter, userMessage('下周末去上海')));

    // 必填齐全后继续澄清可选项，但允许用户随时以「生成」跳过
    expect(text).toContain('1. 几个人一起？');
    expect(text).toContain('2. 有没有特别喜欢的类型（美食 / 文化 / 自然）？');
    expect(text).toContain('也可以直接回我「生成」，我按常规安排。');
  });

  it('confirms a complete requirement with a natural-language summary', async () => {
    parseMock.mockResolvedValueOnce(
      full({
        travelers: ['2 人'],
        preferences: { interests: ['美食'], budget_level: 'medium', pace: 'moderate' },
      }),
    );
    const adapter = createRequirementAdapter({ onParsed: vi.fn(), onError: vi.fn() });

    const text = textOf(await collect(adapter, userMessage('下周末去上海')));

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
    // conversation-flow-ui：生成在后台进行，此处只回「已收到并开工」，
    // 不得声称「已生成完毕」（方案由会话内联呈现，无独立完成卡片）。
    expect(textOf(yielded)).toContain('已收到需求');
    expect(textOf(yielded)).not.toContain('行程已生成');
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

describe('requirement-adapter (design D7: 对话消息持久化)', () => {
  beforeEach(() => {
    parseMock.mockReset();
    appendMock.mockReset();
    appendMock.mockResolvedValue({ id: 'm', role: 'user', content: '', created_at: '' });
  });

  function handlers(overrides: Record<string, unknown> = {}) {
    return {
      onParsed: vi.fn(),
      onError: vi.fn(),
      getOffTopicStreak: () => 0,
      getHistory: () => null,
      getConversationId: () => 'c-1',
      onConfirmRequested: vi.fn(),
      ...overrides,
    };
  }

  it('appends user then assistant message to the conversation each turn', async () => {
    parseMock.mockResolvedValueOnce(incomplete); // planning + 缺失 -> 助手回问
    const adapter = createRequirementAdapter(handlers());
    const yielded = await collect(adapter, userMessage('去上海'));
    expect(appendMock).toHaveBeenCalledTimes(2);
    expect(appendMock).toHaveBeenNthCalledWith(1, 'c-1', 'user', '去上海');
    expect(appendMock).toHaveBeenNthCalledWith(2, 'c-1', 'assistant', textOf(yielded));
  });

  it('does not append when there is no conversation', async () => {
    parseMock.mockResolvedValueOnce(complete);
    const adapter = createRequirementAdapter(handlers({ getConversationId: () => null }));
    await collect(adapter, userMessage('去上海'));
    expect(appendMock).not.toHaveBeenCalled();
  });

  it('still yields the reply when append fails (silent degradation)', async () => {
    parseMock.mockResolvedValueOnce(incomplete);
    appendMock.mockRejectedValue(new Error('boom'));
    const adapter = createRequirementAdapter(handlers());
    const yielded = await collect(adapter, userMessage('去上海'));
    expect(yielded).toHaveLength(1);
    // 两轮写入均失败,但被静默吞掉,主流程不受影响
    expect(appendMock).toHaveBeenCalledTimes(2);
  });

  it('on confirm: creates the trip and persists the receipt as the assistant message', async () => {
    parseMock.mockResolvedValueOnce(completeConfirm);
    const onConfirmRequested = vi.fn().mockResolvedValueOnce({ id: 't-1' });
    const adapter = createRequirementAdapter(handlers({ onConfirmRequested }));
    const yielded = await collect(adapter, userMessage('可以生成了'));
    expect(onConfirmRequested).toHaveBeenCalledWith(completeConfirm);
    // conversation-flow-ui：生成在后台进行，此处只回「已收到并开工」，
    // 不得声称「已生成完毕」（方案由会话内联呈现，无独立完成卡片）。
    expect(textOf(yielded)).toContain('已收到需求');
    expect(textOf(yielded)).not.toContain('行程已生成');
    expect(appendMock).toHaveBeenNthCalledWith(1, 'c-1', 'user', '可以生成了');
    expect(appendMock).toHaveBeenNthCalledWith(2, 'c-1', 'assistant', textOf(yielded));
  });

  it('on confirm failure: falls back to the normal planning reply', async () => {
    parseMock.mockResolvedValueOnce(completeConfirm);
    const onConfirmRequested = vi.fn().mockResolvedValueOnce(null);
    const adapter = createRequirementAdapter(handlers({ onConfirmRequested }));
    await collect(adapter, userMessage('可以生成了'));
    expect(appendMock).toHaveBeenCalledTimes(2);
  });

  it('on 404: recreates the conversation and retries the append with the new id', async () => {
    parseMock.mockResolvedValueOnce(incomplete); // 助手回问 -> 产生 user+assistant 两次写入
    let id = 'c-dead';
    const getConversationId = vi.fn(() => id);
    const onConversationLost = vi.fn().mockImplementation(async () => {
      id = 'c-new'; // 模拟组件层重建并回填新 id
    });
    // 首次写入 404,重建后重试成功;助手消息直接写新 id
    appendMock
      .mockRejectedValueOnce(new ApiError('gone', 404, 'not_found'))
      .mockResolvedValue({ id: 'm', role: 'user', content: '', created_at: '' });
    const adapter = createRequirementAdapter(handlers({ getConversationId, onConversationLost }));

    await collect(adapter, userMessage('去上海'));

    // 1) 用户消息:首写 404 -> 触发重建 -> 用新 id 重试一次
    expect(onConversationLost).toHaveBeenCalledTimes(1);
    expect(appendMock).toHaveBeenNthCalledWith(1, 'c-dead', 'user', '去上海');
    expect(appendMock).toHaveBeenNthCalledWith(2, 'c-new', 'user', '去上海');
    // 2) 助手消息:直接写新 id(无 404)
    expect(appendMock).toHaveBeenNthCalledWith(3, 'c-new', 'assistant', expect.any(String));
    expect(appendMock).toHaveBeenCalledTimes(3);
  });

  it('on 404 when recreate fails: degrades silently without retrying', async () => {
    parseMock.mockResolvedValueOnce(incomplete); // 助手回问 -> 产生 user+assistant 两次写入
    const getConversationId = vi.fn(() => 'c-dead');
    const onConversationLost = vi.fn().mockRejectedValue(new Error('recreate failed'));
    appendMock.mockRejectedValue(new ApiError('gone', 404, 'not_found'));
    const adapter = createRequirementAdapter(handlers({ getConversationId, onConversationLost }));

    const yielded = await collect(adapter, userMessage('去上海'));

    // 重建失败(自身抛错)被吞掉:不冒泡到 onError,主流程仍产出回复;各失败 append 触发一次重建尝试,无重试
    expect(yielded).toHaveLength(1);
    expect(onConversationLost).toHaveBeenCalledTimes(2); // user + assistant 各 404 一次
    expect(appendMock).toHaveBeenCalledTimes(2); // 两次均 404,无重试
  });
});

describe('getMissingTokens', () => {
  it('derives missing slots from current field values, not the snapshot', () => {
    expect(getMissingTokens(incomplete)).toEqual(['destination.city', 'date_range']);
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
