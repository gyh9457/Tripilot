import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import { api } from '@/lib/api';
import { ConversationDetail } from '@/components/conversations/conversation-detail';

const mockGet = vi.fn();
const mockTripGet = vi.fn();
vi.mock('@/lib/api', () => ({
  api: {
    conversations: { get: (...args: unknown[]) => mockGet(...args) },
    trips: {
      get: (...args: unknown[]) => mockTripGet(...args),
      parse: vi.fn(),
    },
  },
}));

const sample = {
  id: 'c-1',
  user_id: 'u-1',
  created_at: '',
  updated_at: '',
  messages: [
    { id: 'm1', role: 'user', content: '下周末带娃去上海玩两天', created_at: '' },
    {
      id: 'm2',
      role: 'assistant',
      content: '帮你确认一下：上海 · 2026-09-05 至 2026-09-07（3 天）',
      created_at: '',
    },
  ],
  trip_id: null,
};

const shanghaiTrip = {
  id: 't-1',
  conversation_id: 'c-1',
  destination: { city: '上海', country: '中国' },
  date_range: { start_date: '2026-09-05', end_date: '2026-09-07' },
  preferences: { interests: ['亲子'], budget_level: 'medium', pace: 'moderate' },
  status: 'GENERATED',
  days: [
    {
      id: 'd-1',
      day_number: 1,
      date: '2026-09-05',
      items: [
        {
          id: 'i-1',
          type: 'attraction',
          name: '迪士尼乐园',
          description: '',
          location: null,
          start_time: '09:00',
          end_time: '18:00',
          order: 1,
        },
      ],
    },
  ],
  deleted_at: null,
};

beforeEach(() => {
  mockGet.mockReset();
  mockTripGet.mockReset();
});

describe('ConversationDetail (只读行程视图)', () => {
  it('does not trigger any LLM / trip-generation call', async () => {
    mockGet.mockResolvedValue(sample);
    render(<ConversationDetail id="c-1" />);
    await waitFor(() => expect(mockGet).toHaveBeenCalled());
    expect(api.trips.parse).not.toHaveBeenCalled();
  });

  it('shows an error state when the conversation fetch fails', async () => {
    mockGet.mockRejectedValue(new Error('boom'));
    render(<ConversationDetail id="c-1" />);
    expect(await screen.findByText(/加载会话失败|会话不存在/)).toBeInTheDocument();
  });

  it('renders the structured trip timeline (DayTimeline) with a trip-derived title', async () => {
    mockGet.mockResolvedValue({ ...sample, trip_id: 't-1' });
    mockTripGet.mockResolvedValue(shanghaiTrip);
    render(<ConversationDetail id="c-1" />);
    await waitFor(() => expect(mockGet).toHaveBeenCalledWith('c-1'));
    // 标题由关联行程派生,与续聊头部同源({城市} {N} 日游)。
    expect(await screen.findByText('上海 3 日游')).toBeInTheDocument();
    expect(await screen.findByText('行程方案')).toBeInTheDocument();
    expect(await screen.findByText('迪士尼乐园')).toBeInTheDocument();
  });

  it('renders only the itinerary, not the conversation messages', async () => {
    mockGet.mockResolvedValue({ ...sample, trip_id: 't-1' });
    mockTripGet.mockResolvedValue(shanghaiTrip);
    render(<ConversationDetail id="c-1" />);
    await waitFor(() => expect(mockGet).toHaveBeenCalledWith('c-1'));
    // 只读行程视图不渲染任何对话气泡(原「下周末带娃去上海玩两天」是消息内容)。
    expect(screen.queryByText('下周末带娃去上海玩两天')).toBeNull();
    expect(screen.queryByText(/帮你确认一下/)).toBeNull();
    // 只读:容器内不存在任何可编辑输入框。
    expect(screen.queryByRole('textbox')).toBeNull();
  });

  it('prompts that no trip has been generated when the conversation has no associated trip', async () => {
    mockGet.mockResolvedValue(sample);
    render(<ConversationDetail id="c-1" />);
    await waitFor(() => expect(mockGet).toHaveBeenCalledWith('c-1'));
    expect(await screen.findByText('该会话尚未生成行程')).toBeInTheDocument();
    expect(screen.queryByText('行程方案')).toBeNull();
  });

  it('prompts that no trip has been generated when the associated trip has no days', async () => {
    mockGet.mockResolvedValue({ ...sample, trip_id: 't-1' });
    mockTripGet.mockResolvedValue({ ...shanghaiTrip, days: [] });
    render(<ConversationDetail id="c-1" />);
    await waitFor(() => expect(mockGet).toHaveBeenCalledWith('c-1'));
    expect(await screen.findByText('该会话尚未生成行程')).toBeInTheDocument();
    expect(screen.queryByText('迪士尼乐园')).toBeNull();
  });

  it('shows a trip-load failure state when the associated trip fetch fails', async () => {
    mockGet.mockResolvedValue({ ...sample, trip_id: 't-1' });
    mockTripGet.mockRejectedValue(new Error('boom'));
    render(<ConversationDetail id="c-1" />);
    await waitFor(() => expect(mockGet).toHaveBeenCalledWith('c-1'));
    expect(await screen.findByText('加载行程失败')).toBeInTheDocument();
  });
});
