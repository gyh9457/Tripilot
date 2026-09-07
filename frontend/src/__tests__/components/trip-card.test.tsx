// frontend/src/__tests__/components/trip-card.test.tsx
import { describe, it, expect } from 'vitest';
import { render, screen } from '@testing-library/react';
import { TripCard } from '@/components/trips/trip-card';
import { Trip } from '@/types';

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
});
