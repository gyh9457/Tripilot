import { describe, it, expect } from 'vitest';
import {
  deriveFlowState,
  tripDayCount,
  deriveConversationTitle,
  diffHighlightedItemIds,
  deriveHonestWaitState,
  GENERATION_STAGES,
  STAGE_INTERVAL_MS,
} from '@/lib/assistant/flow-state';
import type { Day, Trip } from '@/types';

function makeTrip(overrides: Partial<Trip> = {}): Trip {
  return {
    id: 't-1',
    conversation_id: 'c-1',
    destination: { city: '上海', country: '中国' },
    date_range: { start_date: '2026-09-05', end_date: '2026-09-07' },
    preferences: { interests: [], budget_level: 'medium', pace: 'moderate' },
    status: 'GENERATED',
    days: [],
    deleted_at: null,
    ...overrides,
  } as unknown as Trip;
}

describe('deriveFlowState', () => {
  it('shows ongoing partial work even when the published plan remains available', () => {
    expect(deriveFlowState({ hasMessages: true, trip: makeTrip(), hasFailure: false, generating: true, hasPlan: true })).toBe('generating');
  });
  it('empty: 无消息', () => {
    expect(
      deriveFlowState({
        hasMessages: false,
        trip: null,
        hasFailure: false,
        generating: false,
        hasPlan: false,
      }),
    ).toBe('empty');
  });
  it('clarifying: 有消息但无行程', () => {
    expect(
      deriveFlowState({
        hasMessages: true,
        trip: null,
        hasFailure: false,
        generating: false,
        hasPlan: false,
      }),
    ).toBe('clarifying');
  });
  it('generated: 已取回方案', () => {
    expect(
      deriveFlowState({
        hasMessages: true,
        trip: makeTrip(),
        hasFailure: false,
        generating: false,
        hasPlan: true,
      }),
    ).toBe('generated');
  });
  it('generating: 有进行中的生成任务', () => {
    expect(
      deriveFlowState({
        hasMessages: true,
        trip: makeTrip({ status: 'PLANNING' as Trip['status'] }),
        hasFailure: false,
        generating: true,
        hasPlan: false,
      }),
    ).toBe('generating');
  });
  it('failed: 有失败消息且无进行中生成', () => {
    expect(
      deriveFlowState({
        hasMessages: true,
        trip: makeTrip(),
        hasFailure: true,
        generating: false,
        hasPlan: false,
      }),
    ).toBe('failed');
  });
  it('generating: 兜底 PLANNING 无方案（含重入续订）', () => {
    expect(
      deriveFlowState({
        hasMessages: true,
        trip: makeTrip({ status: 'PLANNING' as Trip['status'] }),
        hasFailure: false,
        generating: false,
        hasPlan: false,
      }),
    ).toBe('generating');
  });
});

describe('tripDayCount', () => {
  it('含首末日计天数', () => {
    expect(tripDayCount(makeTrip())).toBe(3);
  });
  it('非法区间返回 0', () => {
    expect(
      tripDayCount(makeTrip({ date_range: { start_date: '2026-09-07', end_date: '2026-09-05' } })),
    ).toBe(0);
  });
});

describe('deriveConversationTitle', () => {
  it('无行程回退「新对话」', () => {
    expect(deriveConversationTitle(null)).toBe('新对话');
  });
  it('派生「城市 N 日游」', () => {
    expect(deriveConversationTitle(makeTrip())).toBe('上海 3 日游');
  });
  it('无城市名回退「新对话」', () => {
    expect(deriveConversationTitle(makeTrip({ destination: { city: '', country: '' } }))).toBe(
      '新对话',
    );
  });
  it('无行程但有首条消息时回退到消息文本', () => {
    expect(deriveConversationTitle(null, '去东京玩 5 天')).toBe('去东京玩 5 天');
  });
  it('无行程、消息超长时截断到 30 字', () => {
    expect(deriveConversationTitle(null, '一'.repeat(50))).toBe('一'.repeat(30) + '…');
  });
  it('有行程但无城市名时优先回退到消息文本', () => {
    expect(
      deriveConversationTitle(
        makeTrip({ destination: { city: '', country: '' } }),
        '去东京玩 5 天',
      ),
    ).toBe('去东京玩 5 天');
  });
});

describe('diffHighlightedItemIds', () => {
  const day = (items: { id: string; name: string; start_time?: string }[]): Day =>
    ({
      id: 'd-1',
      day_number: 1,
      date: '2026-09-05',
      items: items.map((i) => ({
        id: i.id,
        name: i.name,
        start_time: i.start_time,
        type: 'attraction',
        description: '',
        location: null,
        end_time: null,
        order: 1,
      })),
    }) as unknown as Day;

  it('首次生成（无上一版）返回空集', () => {
    expect(diffHighlightedItemIds(null, [day([{ id: 'i-1', name: 'A' }])])).toEqual(new Set());
  });
  it('高亮本次新增条目', () => {
    const prev = [day([{ id: 'i-1', name: 'A' }])];
    const next = [
      day([
        { id: 'i-1', name: 'A' },
        { id: 'i-2', name: 'B' },
      ]),
    ];
    expect(diffHighlightedItemIds(prev, next)).toEqual(new Set(['i-2']));
  });
  it('时间有调整的条目也计入高亮', () => {
    const prev = [day([{ id: 'i-1', name: 'A', start_time: '09:00' }])];
    const next = [day([{ id: 'i-1', name: 'A', start_time: '10:00' }])];
    expect(diffHighlightedItemIds(prev, next)).toEqual(new Set(['i-1']));
  });
});

describe('GENERATION_STAGES', () => {
  it('定义 4 个阶段且间隔为正', () => {
    expect(GENERATION_STAGES).toHaveLength(4);
    expect(STAGE_INTERVAL_MS).toBeGreaterThan(0);
  });
});

describe('deriveHonestWaitState (generation-hardening D4)', () => {
  const stageCount = GENERATION_STAGES.length; // 4
  const now = new Date('2026-09-16T12:05:00Z').getTime();

  it('阶段未走完时不进入等待态', () => {
    const s = deriveHonestWaitState({
      stageIndex: 0,
      stageCount,
      createdAt: '2026-09-16T12:04:30Z',
      now,
    });
    expect(s.waiting).toBe(false);
    expect(s.waitedSeconds).toBe(30);
    expect(s.estimatedRemainingSeconds).toBe(90);
  });

  it('阶段走到最后一档 → 诚实等待态', () => {
    const s = deriveHonestWaitState({
      stageIndex: stageCount - 1,
      stageCount,
      createdAt: '2026-09-16T12:00:00Z',
      now,
    });
    expect(s.waiting).toBe(true);
    expect(s.waitedSeconds).toBe(300);
    expect(s.estimatedRemainingSeconds).toBe(0); // 已超默认目标 120s
  });

  it('无 createdAt 时等待秒为 0（不依赖本地计时）', () => {
    const s = deriveHonestWaitState({ stageIndex: stageCount - 1, stageCount, now });
    expect(s.waiting).toBe(true);
    expect(s.waitedSeconds).toBe(0);
    expect(s.estimatedRemainingSeconds).toBe(120);
  });

  it('非法 createdAt 不抛错、等待秒回落 0', () => {
    const s = deriveHonestWaitState({
      stageIndex: stageCount - 1,
      stageCount,
      createdAt: 'not-a-date',
      now,
    });
    expect(s.waiting).toBe(true);
    expect(s.waitedSeconds).toBe(0);
  });

  it('目标秒可注入覆盖默认 120', () => {
    const s = deriveHonestWaitState({
      stageIndex: stageCount - 1,
      stageCount,
      createdAt: '2026-09-16T12:04:30Z',
      now,
      targetSeconds: 120,
    });
    expect(s.waitedSeconds).toBe(30);
    expect(s.estimatedRemainingSeconds).toBe(90);
  });
});
