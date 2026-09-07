// frontend/src/__tests__/components/trip-card.test.tsx
import { describe, it, expect } from 'vitest';
import { render, screen } from '@testing-library/react';
import { TripCard } from '@/components/trips/trip-card';
import { Trip } from '@/types';

const mockTrip: Trip = {
  id: '1',
  destination: { city: '东京', country: '日本' },
  date_range: { start_date: '2026-09-01', end_date: '2026-09-05' },
  preferences: { interests: ['美食', '历史'], budget_level: 'medium', pace: 'moderate' },
  status: 'GENERATED',
  days: [],
  conversation_id: 'conv-1',
  deleted_at: null,
};

describe('TripCard', () => {
  it('renders city and country', () => {
    render(<TripCard trip={mockTrip} />);
    expect(screen.getByText('东京')).toBeDefined();
    expect(screen.getByText('日本')).toBeDefined();
  });

  it('renders status badge', () => {
    render(<TripCard trip={mockTrip} />);
    expect(screen.getByText('已生成')).toBeDefined();
  });

  it('renders interest tags', () => {
    render(<TripCard trip={mockTrip} />);
    expect(screen.getByText('美食')).toBeDefined();
    expect(screen.getByText('历史')).toBeDefined();
  });
});
