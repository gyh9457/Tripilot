import { act, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import type { ItineraryVersion, Trip } from '@/types';

vi.mock('@/lib/api', () => ({ api: { trips: { version: vi.fn() } } }));
import { api } from '@/lib/api';
import { PublishedItinerary } from '@/components/trips/published-itinerary';

const original = {
  id: 't', current_version_id: 'v1', status: 'GENERATED', destination: { city: '厦门', country: '中国' },
  date_range: { start_date: '2099-05-01', end_date: '2099-05-01' }, preferences: {},
  days: [{ id: 'd1', day_number: 1, items: [{ id: 'i1', name: '原方案鼓浪屿', type: 'activity', description: '', order: 0 }] }],
} as Trip;
const saved: ItineraryVersion = { id: 'v1', trip_id: 't', parent_version_id: null, sequence: 1, snapshot: original,
  change_kind: 'generation', change_summary: '首次生成', operation_id: 'op1', run_id: 'r1', created_at: '2026-10-19T00:00:00Z' };

beforeEach(() => vi.mocked(api.trips.version).mockReset());

describe('PublishedItinerary', () => {
  it('keeps the version content when a newer current plan replaces its initial seed', () => {
    const { rerender } = render(<PublishedItinerary tripId="t" versionId="v1" initialTrip={original} current />);
    rerender(<PublishedItinerary tripId="t" versionId="v1" initialTrip={undefined} current={false} />);
    expect(screen.getByText('原方案鼓浪屿', { exact: false })).toBeInTheDocument();
    expect(screen.getByText('历史方案')).toBeInTheDocument();
    expect(api.trips.version).not.toHaveBeenCalled();
  });

  it('loads a historical immutable snapshot after remount instead of reading the latest trip', async () => {
    vi.mocked(api.trips.version).mockResolvedValue(saved);
    render(<PublishedItinerary tripId="t" versionId="v1" current={false} />);
    expect(await screen.findByText('原方案鼓浪屿', { exact: false })).toBeInTheDocument();
    expect(api.trips.version).toHaveBeenCalledWith('t', 'v1', expect.any(AbortSignal));
    expect(screen.getByTestId('published-itinerary')).toHaveAttribute('data-version-id', 'v1');
  });

  it('does not label unreadable history as a current result and allows retry', async () => {
    vi.mocked(api.trips.version).mockRejectedValueOnce(new Error('unavailable')).mockResolvedValueOnce(saved);
    render(<PublishedItinerary tripId="t" versionId="v1" current={false} />);
    await userEvent.setup().click(await screen.findByRole('button', { name: '重新读取方案' }));
    expect(await screen.findByText('原方案鼓浪屿', { exact: false })).toBeInTheDocument();
  });

  it('discards a late old-version response after switching identity', async () => {
    let resolveOld!: (value: ItineraryVersion) => void;
    vi.mocked(api.trips.version).mockReturnValueOnce(new Promise(resolve => { resolveOld = resolve; }));
    const { rerender } = render(<PublishedItinerary tripId="t" versionId="v1" current={false} />);
    const next = { ...original, current_version_id: 'v2', days: [{ ...original.days[0], items: [{ ...original.days[0].items[0], name: '新方案博物馆' }] }] };
    rerender(<PublishedItinerary tripId="t" versionId="v2" initialTrip={next} current />);
    await act(async () => resolveOld(saved));
    expect(screen.getByText('新方案博物馆', { exact: false })).toBeInTheDocument();
    expect(screen.queryByText('原方案鼓浪屿', { exact: false })).not.toBeInTheDocument();
  });
});
