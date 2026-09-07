import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import type { ParsedRequirement } from '@/types';

const push = vi.fn();
const mockRefresh = vi.fn();

const mockApi = vi.hoisted(() => ({
  parse: vi.fn(),
  createTrip: vi.fn(),
  createConv: vi.fn(),
  append: vi.fn(),
  list: vi.fn(),
}));

vi.mock('next/navigation', () => ({
  useRouter: () => ({ push }),
}));

vi.mock('@/lib/api', () => ({
  api: {
    trips: {
      parse: mockApi.parse,
      create: mockApi.createTrip,
    },
    conversations: {
      create: mockApi.createConv,
      append: mockApi.append,
      list: mockApi.list,
    },
  },
}));

// 组件现在依赖全局会话上下文(侧边栏刷新),测试中以受控 mock 注入 refresh
vi.mock('@/lib/conversations-context', () => ({
  useConversations: () => ({ conversations: [], isLoading: false, refresh: mockRefresh }),
}));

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
    mockRefresh.mockReset();
    mockApi.parse.mockReset();
    mockApi.createTrip.mockReset();
    mockApi.createConv.mockReset();
    mockApi.append.mockReset();
    mockApi.list.mockReset();
    mockApi.createConv.mockResolvedValue({
      id: 'c-1',
      user_id: 'u-1',
      title: '新会话',
      created_at: '',
      updated_at: '',
    });
    mockApi.append.mockResolvedValue({ id: 'm-1', role: 'user', content: '', created_at: '' });
    mockApi.createTrip.mockResolvedValue({
      id: 'trip-xyz',
      status: 'PLANNING',
      conversation_id: 'c-1',
      deleted_at: null,
    });
    sessionStorage.clear();
  });

  it('renders the conversation input as the default entry', () => {
    render(<ConversationInput />);
    expect(screen.getByPlaceholderText(PLACEHOLDER)).toBeInTheDocument();
    expect(screen.getByText('告诉我你的旅行想法，我来帮你规划。')).toBeInTheDocument();
  });

  it('triggers parse when a message is submitted', async () => {
    mockApi.parse.mockResolvedValueOnce(complete);
    render(<ConversationInput />);
    await submit('下周末带娃去上海玩两天');
    await waitFor(() => expect(mockApi.parse).toHaveBeenCalled());
  });

  it('no longer renders the form-card summary after parsing', async () => {
    mockApi.parse.mockResolvedValueOnce(complete);
    render(<ConversationInput />);
    await submit('下周末带娃去上海玩两天');
    await waitFor(() => expect(mockApi.parse).toHaveBeenCalled());
    // 表单卡片(可编辑摘要 + 确认按钮)已被对话流取代
    expect(screen.queryByText('需求摘要')).toBeNull();
    expect(screen.queryByRole('button', { name: '确认生成行程' })).toBeNull();
  });

  it('generates a trip and shows an inline receipt on confirm (no auto-navigate)', async () => {
    mockApi.parse.mockResolvedValueOnce(completeConfirm);
    render(<ConversationInput />);
    await submit('可以生成了');

    // 不自动跳转:创建完成后先出现对话内回执卡
    await waitFor(() => expect(mockApi.createTrip).toHaveBeenCalled());
    expect(push).not.toHaveBeenCalled();
    expect(await screen.findByText('行程已生成')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: '查看完整行程' })).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: '查看完整行程' }));
    expect(push).toHaveBeenCalledWith('/trips/trip-xyz');
  });

  it('shows a friendly message when parse fails', async () => {
    mockApi.parse.mockRejectedValueOnce(new Error('boom'));
    render(<ConversationInput />);
    await submit('???');
    expect(await screen.findByText(/修改上方的描述重新发送/)).toBeInTheDocument();
  });

  it('soft-guides a first off_topic and escalates the boundary after two', async () => {
    mockApi.parse.mockResolvedValue(offTopic);
    render(<ConversationInput />);

    await submit('帮我写代码');
    expect(await screen.findByText(/换种方式描述你的旅行想法/)).toBeInTheDocument();
    expect(screen.queryByText(/只处理与出行、行程相关的问题/)).toBeNull();

    await submit('再帮我写个脚本');
    expect((await screen.findAllByText(/只处理与出行、行程相关的问题/)).length).toBeGreaterThan(0);
  });

  it('resets the off-topic streak once a planning intent returns', async () => {
    render(<ConversationInput />);

    mockApi.parse.mockResolvedValueOnce(offTopic);
    await submit('帮我写代码');
    expect(await screen.findByText(/换种方式描述你的旅行想法/)).toBeInTheDocument();

    mockApi.parse.mockResolvedValueOnce(complete);
    await submit('下周末去上海');
    expect(screen.queryByText(/换种方式描述你的旅行想法/)).toBeNull();
  });

  it('keeps offTopicNotice separate from parseError (no cross-talk)', async () => {
    mockApi.parse.mockResolvedValueOnce(offTopic);
    render(<ConversationInput />);
    await submit('帮我写代码');
    expect(await screen.findByText(/换种方式描述你的旅行想法/)).toBeInTheDocument();

    mockApi.parse.mockRejectedValueOnce(new Error('boom'));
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

  it('reuses a pending empty conversation instead of stacking new ones (design D2)', async () => {
    const first = render(<ConversationInput />);
    await waitFor(() => expect(mockApi.createConv).toHaveBeenCalledTimes(1));
    expect(sessionStorage.getItem('pending_conversation_id')).toBe('c-1');
    expect(mockRefresh).toHaveBeenCalled();
    first.unmount();

    // 同标签页再次进入:应复用已记录的空会话,不再创建
    mockApi.createConv.mockClear();
    const second = render(<ConversationInput />);
    await waitFor(() => expect(mockRefresh).toHaveBeenCalled());
    expect(mockApi.createConv).not.toHaveBeenCalled();
    expect(sessionStorage.getItem('pending_conversation_id')).toBe('c-1');
    second.unmount();
  });

  it('associates the trip with the active conversation and clears the pending marker (design D2/D7)', async () => {
    mockApi.parse.mockResolvedValueOnce(completeConfirm);
    render(<ConversationInput />);
    await waitFor(() => expect(mockApi.createConv).toHaveBeenCalledTimes(1));
    expect(sessionStorage.getItem('pending_conversation_id')).toBe('c-1');

    await submit('可以生成了');
    await waitFor(() => expect(mockApi.createTrip).toHaveBeenCalled());
    const payload = mockApi.createTrip.mock.calls[0][0] as { conversation_id?: string };
    expect(payload.conversation_id).toBe('c-1');
    expect(sessionStorage.getItem('pending_conversation_id')).toBeNull();
    // 挂载时刷新一次,建行程时再刷新一次
    expect(mockRefresh).toHaveBeenCalledTimes(2);
  });

  it('persists each turn to the active conversation (user then assistant, design D7)', async () => {
    mockApi.parse.mockResolvedValue(complete);
    render(<ConversationInput />);
    await waitFor(() => expect(mockApi.createConv).toHaveBeenCalledTimes(1));

    await submit('下周末带娃去上海玩两天');
    await waitFor(() => expect(mockApi.parse).toHaveBeenCalled());

    // 一轮对话触发两次 append:先 user 后 assistant,且都落在同一个会话
    await waitFor(() => expect(mockApi.append).toHaveBeenCalledTimes(2));
    expect(mockApi.append).toHaveBeenNthCalledWith(1, 'c-1', 'user', '下周末带娃去上海玩两天');
    const assistantCall = mockApi.append.mock.calls[1];
    expect(assistantCall[0]).toBe('c-1');
    expect(assistantCall[1]).toBe('assistant');
  });
});
