import { describe, it, expect, vi, beforeEach } from 'vitest';
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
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
    expect(screen.getByRole('link', { name: /返回会话/ })).toHaveAttribute('href', '/conversations/c-1');
    expect(await screen.findByText(/加载会话失败|会话不存在/)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /返回会话/ })).toHaveAttribute('href', '/conversations/c-1');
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
    expect(screen.queryByText('下周末带娃去上海玩两天')).toBeNull();
    expect(screen.queryByText(/帮你确认一下/)).toBeNull();
    expect(screen.queryByRole('textbox')).toBeNull();
    expect(api.trips.parse).not.toHaveBeenCalled();
  });

  it('summarizes a single-day itinerary without day navigation', async () => {
    mockGet.mockResolvedValue({ ...sample, trip_id: 't-1' });
    mockTripGet.mockResolvedValue({
      ...shanghaiTrip,
      destination: { ...shanghaiTrip.destination, region: '浦东新区' },
      preferences: { ...shanghaiTrip.preferences, accommodation_type: '亲子酒店' },
    });
    render(<ConversationDetail id="c-1" />);

    expect(await screen.findByRole('heading', { level: 1, name: '上海 3 日游' })).toBeInTheDocument();
    for (const text of [
      '上海 · 浦东新区',
      '9月5日 - 9月7日',
      '1 天 · 1 项安排',
      '节奏适中',
      '舒适预算',
      '亲子酒店',
      '亲子',
    ]) {
      expect(screen.getByText(text)).toBeInTheDocument();
    }
    expect(screen.queryByRole('navigation', { name: '按天跳转' })).not.toBeInTheDocument();
    expect(screen.queryByRole('img')).not.toBeInTheDocument();
    expect(screen.queryByLabelText('图片占位')).not.toBeInTheDocument();
  });

  it('links to the selected day card in a multi-day itinerary', async () => {
    mockGet.mockResolvedValue({ ...sample, trip_id: 't-1' });
    mockTripGet.mockResolvedValue({
      ...shanghaiTrip,
      days: [...shanghaiTrip.days, { id: 'd-2', day_number: 2, date: '2026-09-06', items: [] }],
    });
    render(<ConversationDetail id="c-1" />);

    const nav = await screen.findByRole('navigation', { name: '按天跳转' });
    const firstDay = within(nav).getByRole('link', { name: '第 1 天 9月5日' });
    const secondDay = within(nav).getByRole('link', { name: '第 2 天 9月6日' });
    expect(firstDay).toHaveAttribute('aria-current', 'location');

    const secondCard = screen.getByRole('region', { name: '第 2 天 2026年9月6日 周日' });
    expect(secondDay).toHaveAttribute('href', `#${secondCard.id}`);
    expect(within(secondCard).getByText('Day 2')).toBeInTheDocument();
    expect(within(secondCard).getByText('0 站')).toBeInTheDocument();
    expect(within(secondCard).getByText('暂无安排')).toBeInTheDocument();
    secondCard.scrollIntoView = vi.fn();

    fireEvent.click(secondDay);
    expect(secondCard).toHaveFocus();
    expect(secondCard.scrollIntoView).toHaveBeenCalled();
    expect(secondDay).toHaveAttribute('aria-current', 'location');
    expect(firstDay).not.toHaveAttribute('aria-current');
  });

  it('loads only allowed covers and removes a cover that fails to load', async () => {
    mockGet.mockResolvedValue({ ...sample, trip_id: 't-1' });
    mockTripGet.mockResolvedValue({
      ...shanghaiTrip,
      days: [
        { ...shanghaiTrip.days[0], cover_image: 'http://store.is.autonavi.com/park.jpg' },
        { id: 'd-2', day_number: 2, date: null, items: [], cover_image: 'https://example.com/park.jpg' },
      ],
    });
    render(<ConversationDetail id="c-1" />);

    const cover = await screen.findByRole('img', { name: '第 1 天封面' });
    expect(cover).toHaveAttribute('src', 'https://store.is.autonavi.com/park.jpg');
    expect(cover).toHaveAttribute('referrerpolicy', 'no-referrer');
    expect(screen.getAllByRole('img')).toHaveLength(1);

    fireEvent.error(cover);
    expect(screen.queryByRole('img')).not.toBeInTheDocument();
    expect(screen.queryByLabelText('图片占位')).not.toBeInTheDocument();
  });

  it('shows each time once and limits locations to readable addresses or names', async () => {
    const [day] = shanghaiTrip.days;
    const [attraction] = day.items;
    mockGet.mockResolvedValue({ ...sample, trip_id: 't-1' });
    mockTripGet.mockResolvedValue({
      ...shanghaiTrip,
      days: [
        {
          ...day,
          items: [
            {
              ...attraction,
              start_time: '09:00:00',
              end_time: '18:00:00',
              location: { lat: 31.14, lng: 121.65 },
            },
            {
              ...attraction,
              id: 'i-2',
              name: '午餐',
              type: 'restaurant',
              start_time: null,
              end_time: null,
              location: { address: '申迪西路', name: '隐藏的备用地址' },
            },
            {
              ...attraction,
              id: 'i-3',
              name: '返程',
              type: 'transport',
              start_time: null,
              end_time: '20:00:00',
              location: { name: '迪士尼站' },
            },
          ],
        },
      ],
    });
    render(<ConversationDetail id="c-1" />);

    const dayCard = await screen.findByRole('region', { name: /^第 1 天/ });
    expect(within(dayCard).getByText('3 站')).toBeInTheDocument();
    expect(within(dayCard).getAllByText(/09:00/)).toHaveLength(1);
    expect(within(dayCard).getByText('09:00')).toBeInTheDocument();
    expect(within(dayCard).getAllByText(/18:00/)).toHaveLength(1);
    for (const text of ['至 18:00', '灵活安排', '至 20:00', '景点', '餐饮', '交通', '申迪西路', '迪士尼站']) {
      expect(within(dayCard).getByText(text)).toBeInTheDocument();
    }
    expect(within(dayCard).queryByText(/31\.14|121\.65|隐藏的备用地址|--:--/)).not.toBeInTheDocument();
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
