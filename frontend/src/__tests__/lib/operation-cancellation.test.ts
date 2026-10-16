import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { ApiError } from '@/types';
import { api } from '@/lib/api';
import { cancelOperation, waitForCancellation, cancellationPending, releaseExecution, waitForExecution } from '@/lib/operation-cancellation';
vi.mock('@/lib/api', () => ({ api: { operations: { cancel: vi.fn(), get: vi.fn() } } }));
describe('persistent operation cancellation', () => {
  beforeEach(() => { localStorage.clear(); vi.resetAllMocks(); });
  afterEach(() => vi.useRealTimers());
  it('cancels once admission appears after the initial unknown-operation retries', async () => {
    vi.useFakeTimers();
    localStorage.setItem('tripilot:cancel:c', 'op');
    vi.mocked(api.operations.get)
      .mockRejectedValueOnce(new ApiError('pending admission', 404, 'not_found'))
      .mockRejectedValueOnce(new ApiError('pending admission', 404, 'not_found'))
      .mockRejectedValueOnce(new ApiError('pending admission', 404, 'not_found'))
      .mockResolvedValue({ operation_id: 'op', state: 'running' });
    vi.mocked(api.operations.cancel).mockImplementation(async () => {
      if (vi.mocked(api.operations.get).mock.calls.length < 4) throw new ApiError('pending admission', 404, 'not_found');
      return { operation_id: 'op', state: 'cancelled' };
    });
    const pending = waitForCancellation('c');
    await vi.advanceTimersByTimeAsync(4000);
    await expect(pending).resolves.toBe(true);
    expect(cancellationPending('c')).toBeNull();
  });

  it('continues observing a known active owner when the original tab has left', async () => {
    vi.useFakeTimers();
    localStorage.setItem('tripilot:active-operation:c', 'op');
    vi.mocked(api.operations.get).mockImplementation(async () => ({ operation_id: 'op', state: vi.mocked(api.operations.get).mock.calls.length > 31 ? 'succeeded' : 'running' }));
    const pending = waitForExecution('c');
    await vi.advanceTimersByTimeAsync(160_000);
    await expect(pending).resolves.toBe(true);
  });

  it('releases only the matching shared owner and wakes other pending sends', async () => {
    localStorage.setItem('tripilot:active-operation:c', 'new-owner');
    releaseExecution('c', 'old-owner');
    expect(localStorage.getItem('tripilot:active-operation:c')).toBe('new-owner');
    vi.mocked(api.operations.get).mockResolvedValue({ operation_id: 'new-owner', state: 'succeeded' });
    await expect(waitForExecution('c')).resolves.toBe(true);
    releaseExecution('c', 'new-owner');
    expect(localStorage.getItem('tripilot:active-operation:c')).toBeNull();
  });

  it('persists the intent before contacting the server and waits for confirmed termination', async () => {
    vi.mocked(api.operations.cancel).mockImplementation(async (id) => {
      expect(cancellationPending('c')).toBe(id);
      return { operation_id: id, state: 'cancel_requested' };
    });
    vi.mocked(api.operations.get).mockResolvedValue({ operation_id: 'op', state: 'cancelled' });
    await cancelOperation('c', 'op');
    await waitForCancellation('c');
    expect(cancellationPending('c')).toBeNull();
    expect(api.operations.cancel).toHaveBeenCalledWith('op');
  });
  it('keeps intent after a lost cancellation response for recovery', async () => {
    vi.mocked(api.operations.cancel).mockRejectedValue(new TypeError('lost'));
    await cancelOperation('c', 'op');
    expect(cancellationPending('c')).toBe('op');
  });
  it('does not treat cancel_requested as terminal', async () => {
    vi.mocked(api.operations.cancel).mockResolvedValue({ operation_id: 'op', state: 'cancel_requested' });
    await cancelOperation('c', 'op');
    expect(cancellationPending('c')).toBe('op');
  });
});
