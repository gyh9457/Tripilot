import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import type { ParsedRequirement } from '@/types';

const push = vi.fn();
vi.mock('next/navigation', () => ({
  useRouter: () => ({ push }),
}));

vi.mock('@/lib/api', () => ({
  api: {
    trips: {
      parse: vi.fn(),
      create: vi.fn(),
    },
  },
}));

import { api } from '@/lib/api';
const parseMock = api.trips.parse as ReturnType<typeof vi.fn>;
const createMock = api.trips.create as ReturnType<typeof vi.fn>;

import { ConversationInput } from '@/components/trips/conversation-input';

const PLACEHOLDER = '描述你的旅行需求，例如：下周末带娃去上海玩两天';

function fullParsed(): ParsedRequirement {
  return {
    destination: { city: '上海', country: '中国' },
    date_range: { start_date: '2026-09-05', end_date: '2026-09-07' },
    preferences: { interests: ['美食'], budget_level: 'medium', pace: 'moderate' },
    travelers: [],
    constraints: [],
    must_visit: [],
    missing_required: [],
    intent: 'planning',
  };
}

function incompleteParsed(): ParsedRequirement {
  return {
    destination: null,
    date_range: null,
    preferences: { interests: [], budget_level: 'medium', pace: 'moderate' },
    travelers: [],
    constraints: [],
    must_visit: [],
    missing_required: ['destination', 'date_range'],
    intent: 'planning',
  };
}

function offTopicParsed(): ParsedRequirement {
  return {
    destination: null,
    date_range: null,
    preferences: { interests: [], budget_level: 'medium', pace: 'moderate' },
    travelers: [],
    constraints: [],
    must_visit: [],
    missing_required: ['destination', 'date_range'],
    intent: 'off_topic',
  };
}

async function submit(text: string) {
  const user = userEvent.setup();
  const textarea = screen.getByPlaceholderText(PLACEHOLDER);
  await user.type(textarea, text);
  await user.click(screen.getByRole('button', { name: '发送' }));
}

describe('ConversationInput', () => {
  beforeEach(() => {
    push.mockReset();
    parseMock.mockReset();
    createMock.mockReset();
  });

  it('renders the conversation input as the default entry', () => {
    render(<ConversationInput />);
    expect(screen.getByPlaceholderText(PLACEHOLDER)).toBeInTheDocument();
    expect(screen.getByText('告诉我你的旅行想法，我来帮你规划。')).toBeInTheDocument();
  });

  it('triggers parse when a message is submitted', async () => {
    parseMock.mockResolvedValueOnce(fullParsed());
    render(<ConversationInput />);
    await submit('下周末带娃去上海玩两天');
    await waitFor(() => expect(parseMock).toHaveBeenCalled());
  });

  it('shows an editable summary for a complete parse result', async () => {
    parseMock.mockResolvedValueOnce(fullParsed());
    render(<ConversationInput />);
    await submit('下周末带娃去上海玩两天');
    expect(await screen.findByText('需求摘要')).toBeInTheDocument();
    expect(screen.getByDisplayValue('上海')).toBeInTheDocument();
  });

  it('highlights missing fields for an incomplete parse result', async () => {
    parseMock.mockResolvedValueOnce(incompleteParsed());
    render(<ConversationInput />);
    await submit('想去海边');
    expect(await screen.findByText(/请先补全/)).toBeInTheDocument();
    expect(screen.getAllByText('待补全')).toHaveLength(2);
  });

  it('generates a trip and navigates after confirm with a complete result', async () => {
    parseMock.mockResolvedValueOnce(fullParsed());
    createMock.mockResolvedValueOnce({ id: 'trip-xyz', status: 'generating' });
    render(<ConversationInput />);
    await submit('下周末带娃去上海玩两天');

    const confirm = await screen.findByRole('button', { name: '确认生成行程' });
    expect(confirm).not.toBeDisabled();
    fireEvent.click(confirm);

    await waitFor(() =>
      expect(createMock).toHaveBeenCalledWith({
        destination: { city: '上海', country: '中国' },
        date_range: { start_date: '2026-09-05', end_date: '2026-09-07' },
        preferences: { interests: ['美食'], budget_level: 'medium', pace: 'moderate' },
      }),
    );
    expect(push).toHaveBeenCalledWith('/trips/trip-xyz');
  });

  it('disables confirm when the result is incomplete', async () => {
    parseMock.mockResolvedValueOnce(incompleteParsed());
    render(<ConversationInput />);
    await submit('想去海边');
    const confirm = await screen.findByRole('button', { name: '确认生成行程' });
    expect(confirm).toBeDisabled();
  });

  it('enables confirm once the missing fields are filled in', async () => {
    parseMock.mockResolvedValueOnce(incompleteParsed());
    createMock.mockResolvedValueOnce({ id: 'trip-abc', status: 'generating' });
    const { container } = render(<ConversationInput />);
    await submit('想去海边');

    const confirm = await screen.findByRole('button', { name: '确认生成行程' });
    expect(confirm).toBeDisabled();

    const [startDate, endDate] = container.querySelectorAll<HTMLInputElement>(
      'input[type="date"]',
    );
    fireEvent.change(startDate, { target: { value: '2026-09-05' } });
    fireEvent.change(endDate, { target: { value: '2026-09-07' } });
    fireEvent.change(screen.getByPlaceholderText('城市'), { target: { value: '上海' } });
    fireEvent.change(screen.getByPlaceholderText('国家'), { target: { value: '中国' } });

    await waitFor(() => expect(confirm).not.toBeDisabled());
    expect(screen.queryByText('待补全')).not.toBeInTheDocument();
    expect(screen.queryByText(/请先补全/)).not.toBeInTheDocument();

    fireEvent.click(confirm);
    await waitFor(() =>
      expect(createMock).toHaveBeenCalledWith({
        destination: { city: '上海', country: '中国', region: null },
        date_range: { start_date: '2026-09-05', end_date: '2026-09-07' },
        preferences: { interests: [], budget_level: 'medium', pace: 'moderate' },
      }),
    );
    expect(push).toHaveBeenCalledWith('/trips/trip-abc');
  });

  it('does not force a persistent scrollbar on the thread viewport', () => {
    // 守护 vendored 源码的本地定制:重跑 `assistant-ui add` 会把 overflow-y-scroll 装回来
    const { container } = render(<ConversationInput />);
    const viewport = container.querySelector('[data-slot="aui_thread-viewport"]');
    expect(viewport).not.toBeNull();
    expect(viewport?.className).not.toContain('overflow-y-scroll');
  });

  it('shows a friendly message when parse fails', async () => {
    parseMock.mockRejectedValueOnce(new Error('boom'));
    render(<ConversationInput />);
    await submit('???');
    expect(await screen.findByText(/修改上方的描述重新发送/)).toBeInTheDocument();
  });

  it('shows the soft guide on first off_topic and escalates the boundary after two', async () => {
    parseMock.mockResolvedValue(offTopicParsed());
    render(<ConversationInput />);

    await submit('帮我写代码');
    // 首轮离题:软引导横幅出现,且未声明边界、未展示空白摘要
    expect(await screen.findByText(/换种方式描述你的旅行想法/)).toBeInTheDocument();
    expect(screen.queryByText(/只处理与出行、行程相关的问题/)).toBeNull();
    expect(screen.queryByText('需求摘要')).toBeNull();

    await submit('再帮我写个脚本');
    // 连续两轮离题:升级为边界声明
    expect((await screen.findAllByText(/只处理与出行、行程相关的问题/)).length).toBeGreaterThan(0);
    expect(screen.queryByText('需求摘要')).toBeNull();
  });

  it('resets the off-topic streak and clears the notice once a planning intent returns', async () => {
    render(<ConversationInput />);

    parseMock.mockResolvedValueOnce(offTopicParsed());
    await submit('帮我写代码');
    expect(await screen.findByText(/换种方式描述你的旅行想法/)).toBeInTheDocument();

    parseMock.mockResolvedValueOnce(fullParsed());
    await submit('下周末去上海');
    // 转回规划意图:离题横幅清除,展示可编辑摘要
    expect(screen.queryByText(/换种方式描述你的旅行想法/)).toBeNull();
    expect(await screen.findByText('需求摘要')).toBeInTheDocument();
  });

  it('keeps offTopicNotice separate from parseError (no cross-talk)', async () => {
    parseMock.mockResolvedValueOnce(offTopicParsed());
    render(<ConversationInput />);
    await submit('帮我写代码');
    expect(await screen.findByText(/换种方式描述你的旅行想法/)).toBeInTheDocument();

    parseMock.mockRejectedValueOnce(new Error('boom'));
    await submit('???');
    // 解析失败走 parseError 横幅,离题横幅应被清除(两状态互不串扰)
    expect(await screen.findByText(/修改上方的描述重新发送/)).toBeInTheDocument();
    expect(screen.queryByText(/换种方式描述你的旅行想法/)).toBeNull();
  });
});
