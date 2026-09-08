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
    { id: 'm2', role: 'assistant', content: '帮你确认一下：上海 · 2026-09-05 至 2026-09-07（3 天）', created_at: '' },
  ],
  trip_id: null,
};

beforeEach(() => {
  mockGet.mockReset();
  mockTripGet.mockReset();
});

describe('ConversationDetail (design D3: 只读回放)', () => {
  it('renders the message history in order and is read-only (no input)', async () => {
    mockGet.mockResolvedValue(sample);
    render(<ConversationDetail id="c-1" />);
    await waitFor(() => expect(mockGet).toHaveBeenCalledWith('c-1'));
    // 首条用户消息既作为标题(由首条用户消息派生)也作为气泡出现,故用 getAllByText
    expect(screen.getAllByText('下周末带娃去上海玩两天').length).toBeGreaterThanOrEqual(1);
    expect(
      screen.getByText(/帮你确认一下：上海 · 2026-09-05 至 2026-09-07/),
    ).toBeInTheDocument();
    // 只读:容器内不存在任何可编辑输入框
    expect(screen.queryByRole('textbox')).toBeNull();
  });

  it('does not trigger any LLM / trip-generation call', async () => {
    mockGet.mockResolvedValue(sample);
    render(<ConversationDetail id="c-1" />);
    await waitFor(() => expect(mockGet).toHaveBeenCalled());
    expect(api.trips.parse).not.toHaveBeenCalled();
  });

  it('shows an error state when the fetch fails', async () => {
    mockGet.mockRejectedValue(new Error('boom'));
    render(<ConversationDetail id="c-1" />);
    expect(await screen.findByText(/加载会话失败|会话不存在/)).toBeInTheDocument();
  });

  it('renders GENERATION_FAILED messages via the dedicated failure bubble (design D4)', async () => {
    mockGet.mockResolvedValue({
      ...sample,
      messages: [
        ...sample.messages,
        {
          id: 'm-fail',
          role: 'assistant',
          content: '生成超时，请稍后重试',
          type: 'GENERATION_FAILED',
          created_at: '',
        },
      ],
    });
    render(<ConversationDetail id="c-1" />);
    await waitFor(() => expect(mockGet).toHaveBeenCalled());
    expect(await screen.findByTestId('generation-failure-bubble')).toBeInTheDocument();
    // 只读场景下不提供重试
    expect(screen.queryByText('重试生成')).toBeNull();
  });

  it('renders the structured trip timeline (DayTimeline) when the conversation has an associated trip (T7/G1)', async () => {
    mockGet.mockResolvedValue({ ...sample, trip_id: 't-1' });
    mockTripGet.mockResolvedValue({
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
    });
    render(<ConversationDetail id="c-1" />);
    await waitFor(() => expect(mockGet).toHaveBeenCalledWith('c-1'));
    expect(await screen.findByText('行程方案')).toBeInTheDocument();
    expect(await screen.findByText('迪士尼乐园')).toBeInTheDocument();
  });
});
