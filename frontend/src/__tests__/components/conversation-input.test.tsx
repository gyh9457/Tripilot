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

function full(overrides: Partial<ParsedRequirement> = {}): ParsedRequirement {
  return {
    destination: { city: '上海', country: '中国' },
    date_range: { start_date: '2026-09-05', end_date: '2026-09-07' },
    preferences: { interests: ['美食'], budget_level: 'medium', pace: 'moderate' },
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
const offTopic = full({
  destination: null,
  date_range: null,
  missing_required: ['destination', 'date_range'],
  intent: 'off_topic',
});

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
    parseMock.mockResolvedValueOnce(complete);
    render(<ConversationInput />);
    await submit('下周末带娃去上海玩两天');
    await waitFor(() => expect(parseMock).toHaveBeenCalled());
  });

  it('no longer renders the form-card summary after parsing', async () => {
    parseMock.mockResolvedValueOnce(complete);
    render(<ConversationInput />);
    await submit('下周末带娃去上海玩两天');
    await waitFor(() => expect(parseMock).toHaveBeenCalled());
    // 表单卡片(可编辑摘要 + 确认按钮)已被对话流取代
    expect(screen.queryByText('需求摘要')).toBeNull();
    expect(screen.queryByRole('button', { name: '确认生成行程' })).toBeNull();
  });

  it('generates a trip and shows an inline receipt on confirm (no auto-navigate)', async () => {
    parseMock.mockResolvedValueOnce(completeConfirm);
    createMock.mockResolvedValueOnce({ id: 'trip-xyz', status: 'generating' });
    render(<ConversationInput />);
    await submit('可以生成了');

    // 不自动跳转:创建完成后先出现对话内回执卡
    await waitFor(() => expect(createMock).toHaveBeenCalled());
    expect(push).not.toHaveBeenCalled();
    expect(await screen.findByText('行程已生成')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: '查看完整行程' })).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: '查看完整行程' }));
    expect(push).toHaveBeenCalledWith('/trips/trip-xyz');
  });

  it('shows a friendly message when parse fails', async () => {
    parseMock.mockRejectedValueOnce(new Error('boom'));
    render(<ConversationInput />);
    await submit('???');
    expect(await screen.findByText(/修改上方的描述重新发送/)).toBeInTheDocument();
  });

  it('soft-guides a first off_topic and escalates the boundary after two', async () => {
    parseMock.mockResolvedValue(offTopic);
    render(<ConversationInput />);

    await submit('帮我写代码');
    expect(await screen.findByText(/换种方式描述你的旅行想法/)).toBeInTheDocument();
    expect(screen.queryByText(/只处理与出行、行程相关的问题/)).toBeNull();

    await submit('再帮我写个脚本');
    expect((await screen.findAllByText(/只处理与出行、行程相关的问题/)).length).toBeGreaterThan(0);
  });

  it('resets the off-topic streak once a planning intent returns', async () => {
    render(<ConversationInput />);

    parseMock.mockResolvedValueOnce(offTopic);
    await submit('帮我写代码');
    expect(await screen.findByText(/换种方式描述你的旅行想法/)).toBeInTheDocument();

    parseMock.mockResolvedValueOnce(complete);
    await submit('下周末去上海');
    expect(screen.queryByText(/换种方式描述你的旅行想法/)).toBeNull();
  });

  it('keeps offTopicNotice separate from parseError (no cross-talk)', async () => {
    parseMock.mockResolvedValueOnce(offTopic);
    render(<ConversationInput />);
    await submit('帮我写代码');
    expect(await screen.findByText(/换种方式描述你的旅行想法/)).toBeInTheDocument();

    parseMock.mockRejectedValueOnce(new Error('boom'));
    await submit('???');
    expect(await screen.findByText(/修改上方的描述重新发送/)).toBeInTheDocument();
    expect(screen.queryByText(/换种方式描述你的旅行想法/)).toBeNull();
  });

  it('does not force a persistent scrollbar on the thread viewport', () => {
    // 守护 vendored 源码的本地定制:重跑 `assistant-ui add` 会把 overflow-y-scroll 装回来
    const { container } = render(<ConversationInput />);
    const viewport = container.querySelector('[data-slot="aui_thread-viewport"]');
    expect(viewport).not.toBeNull();
    expect(viewport?.className).not.toContain('overflow-y-scroll');
  });
});
