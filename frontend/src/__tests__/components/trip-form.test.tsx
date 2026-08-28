import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { TripForm } from '@/components/trips/trip-form';

const push = vi.fn();

vi.mock('next/navigation', () => ({
  useRouter: () => ({ push }),
}));

vi.mock('@/lib/api', () => ({
  api: {
    trips: {
      create: vi.fn(),
    },
  },
}));

import { api } from '@/lib/api';

const createMock = api.trips.create as ReturnType<typeof vi.fn>;

describe('TripForm', () => {
  beforeEach(() => {
    push.mockReset();
    createMock.mockReset();
  });

  it('navigates to detail page immediately after create returns', async () => {
    createMock.mockResolvedValue({ id: 'trip-123', status: 'generating' });

    render(<TripForm />);

    fireEvent.change(screen.getByLabelText('城市 *'), { target: { value: '东京' } });
    fireEvent.change(screen.getByLabelText('国家 *'), { target: { value: '日本' } });
    fireEvent.change(screen.getByLabelText('开始日期'), { target: { value: '2026-09-01' } });
    fireEvent.change(screen.getByLabelText('结束日期'), { target: { value: '2026-09-05' } });

    fireEvent.click(screen.getByRole('button', { name: '生成行程' }));

    await waitFor(() => {
      expect(push).toHaveBeenCalledWith('/trips/trip-123');
    });
  });
});
