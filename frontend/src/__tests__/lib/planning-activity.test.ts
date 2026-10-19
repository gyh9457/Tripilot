import { toThreadMessages } from '@/lib/conversation-message-utils';
import { describe, expect, it } from 'vitest';
import {
  parseActivity,
  mergeActivities,
  activityAnchor,
  type PlanningActivity,
  type PlanningRun,
} from '@/lib/planning-activity';

const event = {
  conversation_id: 'c',
  trip_id: 't',
  operation_id: 'o',
  run_id: 'r',
  activity_id: 'a',
  seq: 1,
  kind: 'tool',
  code: 'place_search',
  state: 'running',
  occurred_at: '2026-10-16T00:00:00+00:00',
} as PlanningActivity;
describe('planning activity', () => {
  it('accepts registered events and rejects unknown, incomplete or mismatched codes', () => {
    expect(parseActivity(event)).toEqual(event);
    for (const value of [
      { ...event, kind: 'unknown' },
      { ...event, code: 'saving' },
      { ...event, state: 'done' },
      { ...event, run_id: '' },
      { ...event, occurred_at: 'bad' },
      { ...event, summary: 'x'.repeat(161) },
    ])
      expect(parseActivity(value)).toBeNull();
  });
  it('merges updates without regressing and preserves the original running time', () => {
    const done = {
      ...event,
      seq: 5,
      state: 'succeeded',
      occurred_at: '2026-10-16T00:01:00Z',
    } as PlanningActivity;
    const merged = mergeActivities([], [done, event, event]);
    expect(merged).toHaveLength(1);
    expect(merged[0]).toMatchObject({ seq: 5, state: 'succeeded', started_at: event.occurred_at });
    expect(mergeActivities(merged, [{ ...event, run_id: 'other' }])).toHaveLength(2);
  });
  it('places a null-trigger retry before later naive-UTC persisted rounds', () => {
    const messages = toThreadMessages([
      { id: 'u1', role: 'user', content: '开始', created_at: '2026-10-16T00:00:00' },
      { id: 'a1', role: 'assistant', content: '接纳', created_at: '2026-10-16T00:00:01' },
      { id: 'f1', role: 'assistant', content: '失败', type: 'GENERATION_FAILED', created_at: '2026-10-16T00:00:02' },
      { id: 'u2', role: 'user', content: '稍后问题', created_at: '2026-10-16T00:02:00' },
      { id: 'a2', role: 'assistant', content: '稍后回答', created_at: '2026-10-16T00:02:01' },
    ]);
    expect(activityAnchor({ trigger_message_id: null, created_at: '2026-10-16T00:00:03Z', run_id: 'retry' } as PlanningRun, messages)).toBe('f1');
  });
  it('anchors after the triggering request and its assistant reply, before the next round', () => {
    const messages = [
      { id: 'u1', role: 'user', createdAt: new Date('2026-10-16T00:00:00Z') },
      { id: 'a1', role: 'assistant' },
      { id: 'u2', role: 'user' },
    ];
    expect(activityAnchor({ trigger_message_id: 'u1' } as PlanningRun, messages)).toBe('a1');
    expect(
      activityAnchor(
        {
          trigger_message_id: null,
          created_at: '2026-10-15T00:00:00Z',
          run_id: 'r',
        } as PlanningRun,
        messages,
      ),
    ).toBeNull();
  });
});
