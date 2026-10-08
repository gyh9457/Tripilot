import { describe, expect, it } from 'vitest';
import { acceptProgress } from '@/lib/generation-progress';
import type { TripProgressEvent } from '@/lib/api';

const event = (run_id: string, seq: number, stage: TripProgressEvent['stage']): TripProgressEvent => ({
  trip_id: 'trip', run_id, seq, stage, occurred_at: '2026-01-01T00:00:00Z',
});

describe('acceptProgress', () => {
  it('ignores duplicates and out of order events within a run', () => {
    const current = event('run-a', 3, 'validating');
    expect(acceptProgress(current, event('run-a', 3, 'validating'))).toBe(current);
    expect(acceptProgress(current, event('run-a', 2, 'generating'))).toBe(current);
  });

  it('accepts a new run and rejects a late old run', () => {
    const old = event('0199', 8, 'failed');
    const next = event('0200', 0, 'queued');
    expect(acceptProgress(old, next)).toBe(next);
    expect(acceptProgress(next, old)).toBe(next);
  });
});
