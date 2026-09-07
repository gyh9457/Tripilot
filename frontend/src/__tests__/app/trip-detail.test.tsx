import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import { Trip } from '@/types';

const { getMock, streamMock } = vi.hoisted(() => ({
  getMock: vi.fn(),
  streamMock: vi.fn(),
}));

vi.mock('next/navigation', () => ({
  useParams: () => ({ id: '1' }),
  useRouter: () => ({ push: vi.fn(), refresh: vi.fn() }),
}));

vi.mock('next/link', () => ({
  default: ({ href, children }: { href: string; children: React.ReactNode }) => (
    <a href={href}>{children}</a>
  ),
}));

vi.mock('@/lib/api', () => ({
  api: { trips: { get: getMock } },
  streamTripStatus: (id: string, onEvent: (e: unknown) => void) => {
    streamMock(id, onEvent);
    return Promise.resolve();
  },
}));

vi.mock('@/components/trips/day-timeline', () => ({
  DayTimeline: ({ day }: { day: { items: { id: string; name: string }[] } }) => (
    <div>{day.items.map((item) => <span key={item.id}>{item.name}</span>)}</div>
  ),
}));

vi.mock('@/components/trips/delete-button', () => ({
  DeleteButton: () => <button>删除</button>,
}));

import TripDetailPage from '@/app/trips/[id]/page';

const base: Trip = {
  id: '1',
  destination: { city: '东京', country: '日本' },
  date_range: { start_date: '2026-09-01', end_date: '2026-09-03' },
  preferences: { interests: ['美食'], budget_level: 'medium', pace: 'moderate' },
  status: 'PLANNING',
  days: [],
  conversation_id: 'conv-1',
  deleted_at: null,
};

const generated: Trip = {
  ...base,
  status: 'GENERATED',
  days: [
    {
      id: 'd1',
      day_number: 1,
      date: '2026-09-01',
      items: [
        {
          id: 'i1',
          type: 'attraction',
          name: '浅草寺',
          description: '',
          location: null,
          start_time: null,
          end_time: null,
          order: 1,
        },
      ],
    },
  ],
};

describe('TripDetailPage', () => {
  beforeEach(() => {
    getMock.mockReset();
    streamMock.mockReset();
  });

  it('re-fetches the full trip after the stream reports a terminal status', async () => {
    let resolveSecond!: (t: Trip) => void;
    getMock
      .mockImplementationOnce(() => Promise.resolve(base))
      .mockImplementationOnce(() => new Promise<Trip>((res) => { resolveSecond = res; }));
    streamMock.mockImplementation((_id: string, onEvent: (e: unknown) => void) => {
      onEvent({ trip_id: '1', status: 'GENERATED' });
    });

    render(<TripDetailPage />);

    await waitFor(() => expect(getMock).toHaveBeenCalledTimes(2));

    resolveSecond(generated);

    await waitFor(() => {
      expect(screen.getByText('浅草寺')).toBeDefined();
    });
  });

  it('shows a loading indicator while the trip is generating', async () => {
    getMock.mockResolvedValue(base);
    // 状态流不推送任何事件，保持 PLANNING
    streamMock.mockImplementation(() => {});

    render(<TripDetailPage />);

    await waitFor(() => {
      expect(screen.getByText('正在生成你的行程…')).toBeDefined();
    });
  });
});
