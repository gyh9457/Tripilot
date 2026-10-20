import { act, renderHook, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { usePlanningActivities } from '@/hooks/use-planning-activities';
import type { PlanningActivity, PlanningRun } from '@/lib/planning-activity';
const mocks = vi.hoisted(() => ({ runs: vi.fn(), activities: vi.fn() }));
vi.mock('@/lib/api', () => ({
  api: { conversations: { planningRuns: mocks.runs }, trips: { activities: mocks.activities } },
}));
const run = {
  conversation_id: 'c',
  trip_id: 't',
  operation_id: 'o',
  run_id: 'r',
  trigger_message_id: 'u',
  created_at: '2026-10-16T00:00:00Z',
  started_at: null,
  finished_at: null,
  state: 'running',
  history_availability: 'partial',
} as PlanningRun;
const event = (seq: number, activity_id = `a${seq}`): PlanningActivity => ({
  conversation_id: 'c',
  trip_id: 't',
  operation_id: 'o',
  run_id: 'r',
  activity_id,
  seq,
  kind: 'phase',
  code: 'generating',
  state: 'running',
  occurred_at: '2026-10-16T00:00:00Z',
});
describe('usePlanningActivities', () => {
  beforeEach(() => {
    localStorage.clear();
    mocks.runs.mockReset();
    mocks.activities.mockReset();
    mocks.runs.mockResolvedValue({ items: [run], next_cursor: null });
  });
  it('backfills from its own cursor even after a larger live event and drains terminal pages', async () => {
    let resolve!: (value: unknown) => void;
    mocks.activities.mockReturnValueOnce(
      new Promise((r) => {
        resolve = r;
      }),
    );
    const { result } = renderHook(() => usePlanningActivities('c', 'o', true));
    await waitFor(() => expect(mocks.activities).toHaveBeenCalledOnce());
    act(() => result.current.onActivity(event(10)));
    mocks.activities.mockResolvedValue({
      items: [event(2)],
      next_seq: 2,
      has_more: false,
      run_state: 'succeeded',
      history_availability: 'available',
    });
    await act(async () =>
      resolve({
        items: [event(1)],
        next_seq: 1,
        has_more: true,
        run_state: 'running',
        history_availability: 'partial',
      }),
    );
    await waitFor(() => expect(result.current.entries.r).toHaveLength(3));
    expect(mocks.activities.mock.calls[1][2]).toBe(1);
    expect(result.current.entries.r).toHaveLength(3);
    expect(result.current.runs[0].state).toBe('succeeded');
  });
  it('freezes displayed facts at stop and ignores late events and reload backfill', async () => {
    mocks.activities.mockResolvedValue({
      items: [event(1)],
      next_seq: 1,
      has_more: false,
      run_state: 'running',
      history_availability: 'partial',
    });
    const { result, unmount } = renderHook(() => usePlanningActivities('c', 'o', true));
    await waitFor(() => expect(result.current.entries.r).toHaveLength(1));
    act(() => result.current.freeze('o'));
    act(() => result.current.onActivity(event(2)));
    expect(result.current.entries.r).toHaveLength(1);
    localStorage.setItem('tripilot:stopped:c:o', '1');
    unmount();
    mocks.activities.mockClear();
    const restored = renderHook(() => usePlanningActivities('c', 'o', false));
    await waitFor(() => expect(restored.result.current.runs).toHaveLength(1));
    expect(restored.result.current.entries.r).toHaveLength(1);
    expect(mocks.activities).not.toHaveBeenCalled();
  });
  it('does not rewrite a stopped snapshot on repeated storage notifications', async () => {
    mocks.activities.mockResolvedValue({
      items: [event(1)],
      next_seq: 1,
      has_more: false,
      run_state: 'running',
      history_availability: 'partial',
    });
    const { result } = renderHook(() => usePlanningActivities('c', 'o', true));
    await waitFor(() => expect(result.current.entries.r).toHaveLength(1));
    act(() => result.current.freeze('o'));
    const otherTabSnapshot = JSON.stringify([event(2)]);
    localStorage.setItem('tripilot:activity-stop:c:r', otherTabSnapshot);
    localStorage.setItem('tripilot:stopped:c:o', '1');
    act(() => window.dispatchEvent(new StorageEvent('storage', { key: 'tripilot:stopped:c:o' })));
    expect(localStorage.getItem('tripilot:activity-stop:c:r')).toBe(otherTabSnapshot);
    expect(result.current.entries.r).toHaveLength(1);
  });
  it('persists an empty stop boundary before run metadata exists', async () => {
    mocks.runs.mockResolvedValue({ items: [], next_cursor: null });
    const first = renderHook(() => usePlanningActivities('c', 'o', true));
    await waitFor(() => expect(mocks.runs).toHaveBeenCalled());
    act(() => first.result.current.freeze('o'));
    first.unmount();
    mocks.runs.mockResolvedValue({ items: [{ ...run, state: 'cancelled' }], next_cursor: null });
    mocks.activities.mockResolvedValue({
      items: [event(1)],
      next_seq: 1,
      has_more: false,
      run_state: 'cancelled',
      history_availability: 'partial',
    });
    const restored = renderHook(() => usePlanningActivities('c', 'o', false));
    await waitFor(() => expect(restored.result.current.runs).toHaveLength(1));
    await act(async () => {});
    expect(restored.result.current.entries.r ?? []).toEqual([]);
    expect(mocks.activities).not.toHaveBeenCalled();
  });
  it('retries a failed static server-cancelled history read without accepting live events', async () => {
    mocks.runs.mockResolvedValue({ items: [{ ...run, state: 'cancelled' }], next_cursor: null });
    mocks.activities
      .mockRejectedValueOnce(new Error('503'))
      .mockResolvedValue({
        items: [event(1)],
        next_seq: 1,
        has_more: false,
        run_state: 'cancelled',
        history_availability: 'partial',
      });
    const { result } = renderHook(() => usePlanningActivities('c', null, false));
    await waitFor(() => expect(result.current.errors.r).toBe(true));
    await act(async () => result.current.backfill('r'));
    expect(result.current.entries.r).toHaveLength(1);
    act(() => result.current.onActivity(event(2)));
    expect(result.current.entries.r).toHaveLength(1);
    expect(result.current.errors.r).toBe(false);
  });
  it.each([false, true])('keeps published version identity when older activity backfill finishes later (no_change=%s)', async (noChange) => {
    const page = { items: [], next_seq: 0, has_more: false, run_state: 'running', history_availability: 'available' };
    let resolveBackfill!: (value: unknown) => void;
    mocks.activities.mockResolvedValueOnce(page).mockReturnValueOnce(new Promise(resolve => { resolveBackfill = resolve; }));
    const { result } = renderHook(() => usePlanningActivities('c', 'o', false));
    await waitFor(() => expect(result.current.loadingMore).toBe(false));
    await waitFor(() => expect(mocks.activities).toHaveBeenCalledOnce());
    act(() => { void result.current.backfill('r'); });
    await waitFor(() => expect(mocks.activities).toHaveBeenCalledTimes(2));
    mocks.runs.mockResolvedValue({ items: [{ ...run, state: 'succeeded', result_version_id: 'v1', no_change: noChange, revision: { mode: 'partial' } }], next_cursor: null });
    act(() => { void result.current.refresh(); });
    await waitFor(() => expect(result.current.runs[0].result_version_id).toBe('v1'));
    await act(async () => resolveBackfill({ ...page, run_state: 'succeeded' }));
    expect(result.current.runs[0].result_version_id).toBe('v1');
    expect(result.current.runs[0].revision?.mode).toBe('partial');
    expect(result.current.runs[0].no_change).toBe(noChange);
  });

});
