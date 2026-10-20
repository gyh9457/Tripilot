import type { OperationState, ItineraryRevision } from '@/types';

export const ACTIVITY_CODES = {
  phase: ['queued', 'preparing', 'generating', 'validating', 'enriching', 'saving'],
  tool: ['place_search', 'place_detail', 'geocode', 'route_query', 'weather_query', 'map_query'],
  repair: ['validation_repair'],
  fallback: ['map_unavailable'],
} as const;
export type ActivityCode = (typeof ACTIVITY_CODES)[keyof typeof ACTIVITY_CODES][number];
export interface PlanningActivity {
  conversation_id: string;
  trip_id: string;
  operation_id: string;
  run_id: string;
  activity_id: string;
  seq: number;
  kind: keyof typeof ACTIVITY_CODES;
  code: ActivityCode;
  state: 'running' | 'succeeded' | 'failed';
  occurred_at: string;
  subject?: string;
  summary?: string;
}
export interface ActivityEntry extends PlanningActivity {
  started_at?: string;
}
export type HistoryAvailability = 'available' | 'partial' | 'legacy';
export interface PlanningRun {
  revision?: ItineraryRevision | null;
  result_version_id?: string | null;
  no_change?: boolean;
  conversation_id: string;
  trip_id: string;
  operation_id: string;
  run_id: string;
  trigger_message_id: string | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  state: OperationState;
  history_availability: HistoryAvailability;
}
export interface PlanningRunsPage {
  items: PlanningRun[];
  next_cursor: string | null;
}
export interface PlanningActivitiesPage {
  items: PlanningActivity[];
  next_seq: number;
  has_more: boolean;
  run_state: OperationState;
  history_availability: HistoryAvailability;
}
export const ACTIVITY_LABELS: Record<ActivityCode, string> = {
  queued: '已入队，等待开始',
  preparing: '正在准备行程',
  generating: '正在生成行程',
  validating: '正在校验行程',
  enriching: '正在完善行程封面',
  saving: '正在保存行程',
  place_search: '正在搜索地点',
  place_detail: '正在读取地点信息',
  geocode: '正在查询地点位置',
  route_query: '正在查询路线',
  weather_query: '正在查询天气',
  map_query: '正在查询地图信息',
  validation_repair: '正在修正行程',
  map_unavailable: '地图信息查询不可用，继续生成行程',
};
export function parseActivity(value: unknown): PlanningActivity | null {
  if (!value || typeof value !== 'object') return null;
  const e = value as Record<string, unknown>;
  if (
    !['conversation_id', 'trip_id', 'operation_id', 'run_id', 'activity_id'].every(
      (key) => typeof e[key] === 'string' && e[key],
    )
  )
    return null;
  if (
    !Number.isInteger(e.seq) ||
    (e.seq as number) < 1 ||
    typeof e.occurred_at !== 'string' ||
    !Number.isFinite(Date.parse(e.occurred_at))
  )
    return null;
  if (typeof e.kind !== 'string' || !Object.hasOwn(ACTIVITY_CODES, e.kind)) return null;
  const codes: readonly string[] = ACTIVITY_CODES[e.kind as keyof typeof ACTIVITY_CODES];
  if (
    typeof e.code !== 'string' ||
    !codes.includes(e.code) ||
    !['running', 'succeeded', 'failed'].includes(e.state as string)
  )
    return null;
  if (
    [
      ['subject', 80],
      ['summary', 160],
    ].some(
      ([key, limit]) =>
        e[key as string] !== undefined &&
        (typeof e[key as string] !== 'string' ||
          Array.from(e[key as string] as string).length > (limit as number)),
    )
  )
    return null;
  return value as PlanningActivity;
}
export function mergeActivities(
  current: ActivityEntry[],
  incoming: PlanningActivity[],
): ActivityEntry[] {
  const entries = new Map(current.map((e) => [`${e.run_id}:${e.activity_id}`, e]));
  for (const event of incoming) {
    if (!parseActivity(event)) continue;
    const key = `${event.run_id}:${event.activity_id}`;
    const previous = entries.get(key);
    const started = event.state === 'running' ? event.occurred_at : undefined;
    const started_at =
      previous?.started_at && started
        ? Date.parse(previous.started_at) < Date.parse(started)
          ? previous.started_at
          : started
        : (previous?.started_at ?? started);
    entries.set(key, { ...(previous && previous.seq >= event.seq ? previous : event), started_at });
  }
  return [...entries.values()].sort(
    (a, b) =>
      Date.parse(a.started_at ?? a.occurred_at) - Date.parse(b.started_at ?? b.occurred_at) ||
      a.activity_id.localeCompare(b.activity_id),
  );
}
export function runIsActive(state: OperationState): boolean {
  return ['reserved', 'dispatch_pending', 'queued', 'running', 'suspect'].includes(state);
}
export function activityAnchor(
  run: PlanningRun,
  messages: readonly { id?: string; role: string; createdAt?: Date; metadata?: { custom?: Record<string, unknown> } }[],
): string | null {
  let index = run.trigger_message_id
    ? messages.findIndex((m) => m.id === run.trigger_message_id)
    : -1;
  if (index >= 0) {
    const trigger = index;
    while (++index < messages.length && messages[index].role !== 'user') {
      if (messages[index].role === 'assistant' && messages[index].metadata?.custom?.messageType !== 'GENERATION_FAILED') return messages[index].id ?? null;
    }
    return messages[trigger]?.id ?? null;
  }
  const timestamp = Date.parse(run.created_at);
  if (!Number.isFinite(timestamp)) {
    return messages.findLast(message => message.role === 'assistant' && message.metadata?.custom?.messageType !== 'GENERATION_FAILED')?.id ?? messages.at(-1)?.id ?? null;
  }
  for (let i = 0; i < messages.length; i++) {
    const date = messages[i].createdAt;
    if (
      date &&
      (date.getTime() < timestamp ||
        (date.getTime() === timestamp && (messages[i].id ?? '') < run.run_id))
    )
      index = i;
  }
  return index >= 0 ? (messages[index].id ?? null) : null;
}
