// frontend/src/__tests__/lib/conversation-list-utils.test.ts
import { describe, it, expect } from 'vitest';
import type { ConversationSummary } from '@/types';
import { deriveHasTrip, sortByUpdatedAtDesc, formatListDate } from '@/lib/conversations';

function make(overrides: Partial<ConversationSummary>): ConversationSummary {
  return {
    id: 'c1',
    user_id: 'u1',
    created_at: '2026-01-01T00:00:00.000Z',
    updated_at: '2026-01-01T00:00:00.000Z',
    title: 't',
    has_user_message: true,
    ...overrides,
  };
}

describe('deriveHasTrip', () => {
  it('true only when trip_status is GENERATED', () => {
    expect(deriveHasTrip(make({ trip_id: 't1', trip_status: 'GENERATED' }))).toBe(true);
  });
  it('false when trip exists but still PLANNING', () => {
    expect(deriveHasTrip(make({ trip_id: 't1', trip_status: 'PLANNING' }))).toBe(false);
  });
  it('false when no trip at all', () => {
    expect(deriveHasTrip(make({ trip_id: null, trip_status: null }))).toBe(false);
    expect(deriveHasTrip(make({}))).toBe(false);
  });
});

describe('sortByUpdatedAtDesc', () => {
  it('sorts by updated_at descending without mutating input', () => {
    const input = [
      make({ id: 'a', updated_at: '2026-01-01T00:00:00.000Z' }),
      make({ id: 'b', updated_at: '2026-03-01T00:00:00.000Z' }),
      make({ id: 'c', updated_at: '2026-02-01T00:00:00.000Z' }),
    ];
    const out = sortByUpdatedAtDesc(input);
    expect(out.map((c) => c.id)).toEqual(['b', 'c', 'a']);
    expect(input.map((c) => c.id)).toEqual(['a', 'b', 'c']); // 原数组未变
  });
});

describe('formatListDate', () => {
  it('formats a valid iso', () => {
    const s = formatListDate('2026-09-09T08:05:00.000Z');
    expect(typeof s).toBe('string');
    expect(s.length).toBeGreaterThan(0);
  });
  it('returns empty for invalid iso', () => {
    expect(formatListDate('not-a-date')).toBe('');
  });
});
