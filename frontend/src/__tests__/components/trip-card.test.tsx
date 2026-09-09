// frontend/src/__tests__/components/trip-card.test.tsx
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { TripCard } from '@/components/trips/trip-card';
import { Trip } from '@/types';

const mockDelete = vi.fn();
const mockPush = vi.fn();
const mockRefresh = vi.fn();

vi.mock('@/lib/api', () => ({
  api: {
    trips: {
      delete: (...args: unknown[]) => mockDelete(...args),
      get: vi.fn(),
      list: vi.fn(),
      create: vi.fn(),
    },
    conversations: { get: vi.fn(), create: vi.fn() },
  },
}));

vi.mock('next/navigation', () => ({
  useRouter: () => ({ push: mockPush, refresh: mockRefresh }),
}));

const baseTrip: Trip = {
  id: 'trip-1',
  conversation_id: 'conv-1',
  destination: { city: '东京', country: '日本' },
  date_range: { start_date: '2026-09-01', end_date: '2026-09-05' },
  preferences: { interests: ['美食', '历史'], budget_level: 'medium', pace: 'moderate' },
  status: 'GENERATED',
  days: [],
  deleted_at: null,
};

const renderCard = (overrides: Partial<Trip> = {}) =>
  render(<TripCard trip={{ ...baseTrip, ...overrides }} />);

beforeEach(() => {
  mockDelete.mockReset();
  mockPush.mockReset();
  mockRefresh.mockReset();
});

describe('TripCard', () => {
  it('renders city as card title', () => {
    renderCard();
    expect(screen.getByText('东京')).toBeDefined();
  });

  it('renders status badge for GENERATED', () => {
    renderCard({ status: 'GENERATED' });
    expect(screen.getByText('已生成')).toBeDefined();
  });

  it('renders status badge for PLANNING', () => {
    renderCard({ status: 'PLANNING' });
    expect(screen.getByText('规划中')).toBeDefined();
  });

  // ui-trips-list D7：封面文字由「城市 · 首个兴趣」派生；画布无独立兴趣标签行，故不再断言多兴趣。
  it('renders cover text derived from city and first interest', () => {
    renderCard();
    expect(screen.getByText('东京 · 美食')).toBeDefined();
  });

  it('未完成行程卡片跳到续聊会话（不带 readonly）', () => {
    renderCard({ id: 'trip-1', conversation_id: 'conv-A', status: 'PLANNING' });
    const link = screen.getByRole('link');
    expect(link.getAttribute('href')).toBe('/conversations/conv-A');
  });

  it('已完成行程卡片跳到只读会话（?readonly=1）', () => {
    renderCard({ id: 'trip-1', conversation_id: 'conv-B', status: 'GENERATED' });
    const link = screen.getByRole('link');
    expect(link.getAttribute('href')).toBe('/conversations/conv-B?readonly=1');
  });

  // T8（D6/G5）：卡片挂载删除入口，点击经软删并跳回 /trips。
  it('shows a delete entry that triggers soft-delete via api.trips.delete', async () => {
    renderCard();
    // 卡片出现删除入口（不进详情页，落点即卡片）
    const deleteTrigger = screen.getByText('删除');
    expect(deleteTrigger).toBeInTheDocument();
    // 打开确认弹窗
    fireEvent.click(deleteTrigger);
    // 弹窗标题与确认按钮同名（均为「确认删除」），按 role 锁定按钮以避免歧义匹配
    const confirm = await screen.findByRole('button', { name: '确认删除' });
    fireEvent.click(confirm);
    await waitFor(() => expect(mockDelete).toHaveBeenCalledWith('trip-1'));
    expect(mockPush).toHaveBeenCalledWith('/trips');
  });
});
