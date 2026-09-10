import type { ConversationSummary } from '@/types';

// 侧边栏会话列表的纯逻辑，便于 node 环境单测（见 __tests__/lib/conversation-list-utils.test.ts）。
// 不放进组件文件，避免 jsdom 依赖。

/**
 * 是否呈现「已生成行程」标记：以行程状态为准，仅 GENERATED。
 * 不能只看 trip_id —— 行程仍在 PLANNING（生成中）时打标记会误导用户。
 */
export function deriveHasTrip(summary: ConversationSummary): boolean {
  return summary.trip_status === 'GENERATED';
}

/** 按更新时间倒序（最近活动在前）。返回新数组，不改原数组。 */
export function sortByUpdatedAtDesc(list: ConversationSummary[]): ConversationSummary[] {
  return [...list].sort(
    (a, b) => new Date(b.updated_at).getTime() - new Date(a.updated_at).getTime(),
  );
}

/** 列表项时间展示：月/日 + 时:分。非法时间回退空串。 */
export function formatListDate(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '';
  return d.toLocaleString('zh-CN', {
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  });
}
