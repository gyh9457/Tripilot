import type { DateRange, Day, Trip, TripItem } from '@/types';

/**
 * 对话流的五个呈现状态（conversation-flow-ui D1）。
 * 由「有无消息 × 有无关联行程 × 行程状态」三元组派生，不为微调单列状态。
 */
export type FlowState = 'empty' | 'clarifying' | 'generating' | 'failed' | 'generated';

export interface FlowStateInput {
  /** 会话是否已有消息。 */
  hasMessages: boolean;
  /** 会话关联的行程；未关联为 null。 */
  trip: Trip | null;
  /** 会话内是否存在 type=GENERATION_FAILED 的消息。 */
  hasFailure: boolean;
  /** 当前是否有进行中的生成任务（含重新进入会话后的续订）。 */
  generating: boolean;
  /** 是否已取回可呈现的方案（含重新进入时取回的已生成行程）。 */
  hasPlan: boolean;
}

/**
 * 状态派生：单一来源，组件内不再散落布尔判断。
 * - 无消息 → empty（不呈现会话头部）
 * - 有消息、无行程 → clarifying
 * - 已取回方案 → generated
 * - 生成中（含重新进入后的续订）→ generating
 * - 有失败消息且已无进行中的生成 → failed
 * - 其余 PLANNING 情形仍视为生成中
 */
export function deriveFlowState({
  hasMessages,
  trip,
  hasFailure,
  generating,
  hasPlan,
}: FlowStateInput): FlowState {
  if (!hasMessages) return 'empty';
  if (!trip) return 'clarifying';
  if (hasPlan) return 'generated';
  if (generating) return 'generating';
  if (hasFailure) return 'failed';
  return trip.status === 'GENERATED' ? 'generated' : 'generating';
}

/** 行程天数：由日期区间计算，与后端「天数与日期区间相等」的校验口径一致。 */
export function tripDayCount(trip: { date_range?: DateRange | null } | null): number {
  const range = trip?.date_range;
  if (!range) return 0;
  const start = new Date(range.start_date).getTime();
  const end = new Date(range.end_date).getTime();
  if (Number.isNaN(start) || Number.isNaN(end) || end < start) return 0;
  return Math.round((end - start) / 86_400_000) + 1;
}

/**
 * 会话头部标题（D7）：有行程「{城市} {N} 日游」；无行程时回退到会话首条用户消息
 * （与侧边栏一致），两者皆无数据源才回退「新对话」。不接受无数据源的形容词。
 */
export function deriveConversationTitle(trip: Trip | null, fallback?: string): string {
  if (!trip) return fallback ? _truncateTitle(fallback) : '新对话';
  const days = tripDayCount(trip);
  const city = trip.destination?.city?.trim();
  if (!city) return fallback ? _truncateTitle(fallback) : '新对话';
  return days > 0 ? `${city} ${days} 日游` : `${city} 行程`;
}

/** 首条消息标题截断：与后端 `_derive_title` 口径一致（30 字），确保侧边栏/内容区标题同源。 */
function _truncateTitle(text: string, max = 30): string {
  const t = text.trim();
  return t.length > max ? `${t.slice(0, max)}…` : t;
}

/** 条目的比对键：名称 + 开始时间，用于判断本次相对上一版的新增/调整（D6）。 */
function itemKey(item: TripItem): string {
  return `${item.name}::${item.start_time ?? ''}`;
}

/**
 * 求本次相对上一版新增或时间有调整的条目 id。
 * 上一版为空（首次生成）时返回空集合——首次生成不标注「（新增）」。
 */
export function diffHighlightedItemIds(previous: Day[] | null, next: Day[]): Set<string> {
  if (!previous || previous.length === 0) return new Set();
  const before = new Set(previous.flatMap((day) => day.items.map(itemKey)));
  const highlighted = new Set<string>();
  for (const day of next) {
    for (const item of day.items) {
      if (!before.has(itemKey(item))) highlighted.add(item.id);
    }
  }
  return highlighted;
}

/** 生成阶段（D2）：后端不提供阶段信息，由前端呈现层定义并按时间近似推进。 */
export const GENERATION_STAGES = [
  '解析需求',
  '规划每日行程',
  '推荐酒店与餐厅',
  '生成完整方案',
] as const;

/** 每阶段推进间隔（毫秒），与阶段数相乘即为超时上限。 */
export const STAGE_INTERVAL_MS = 3_000;

/**
 * 诚实等待态派生（generation-hardening D4）：阶段清单按节奏走完、但后端行程仍未
 * 终态（PLANNING）时，展示「仍在生成 · 已等待 Xs / 预计还需约 Ys」，不假装完成。
 *
 * - `waiting`：阶段已走到最后一档（即近似进度走完），且仍在生成。
 * - `waitedSeconds`：依后端 `created_at` 时间戳计算，刷新/重连后保持一致（不取本地计时起点）。
 * - `estimatedRemainingSeconds`：粗略估算（默认目标 120s - 已等待），显式标「约」、不承诺精确。
 *
 * 纯函数：便于单测覆盖「阶段走完 + 未终态 → 诚实等待态」分支；`now` 可注入固定值。
 */
export interface HonestWaitState {
  waiting: boolean;
  waitedSeconds: number;
  estimatedRemainingSeconds: number;
}

export function deriveHonestWaitState(args: {
  stageIndex: number;
  stageCount: number;
  createdAt?: string | null;
  now?: number;
  targetSeconds?: number;
}): HonestWaitState {
  const waiting = args.stageIndex >= args.stageCount - 1;
  const now = args.now ?? Date.now();
  let waitedSeconds = 0;
  if (args.createdAt) {
    const started = new Date(args.createdAt).getTime();
    if (!Number.isNaN(started)) {
      waitedSeconds = Math.max(0, Math.floor((now - started) / 1000));
    }
  }
  const target = args.targetSeconds ?? 120;
  const estimatedRemainingSeconds = Math.max(0, target - waitedSeconds);
  return { waiting, waitedSeconds, estimatedRemainingSeconds };
}
