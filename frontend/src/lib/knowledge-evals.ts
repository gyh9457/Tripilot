export type Judgments = Partial<
  Record<
    'citation_supported' | 'rules_satisfied' | 'unknowns_visible' | 'outside_scope_preserved',
    boolean | null
  >
>;
export interface EvalReview {
  row_index: number;
  reviewer_id: string;
  reviewed_at: string;
  judgments: Judgments;
  notes: string;
}
export interface EvalRunSummary {
  id: string;
  created_at: string;
  mode: string;
  split: string;
  case_count: number;
  summary: Record<string, unknown>;
}
export interface EvalRun {
  id: string;
  created_at: string;
  report: { cases?: Record<string, unknown>[]; [key: string]: unknown };
  reviews: EvalReview[];
}
export interface EvalComparison {
  comparable: boolean;
  warnings: string[];
  metrics: {
    strategy: string;
    metric: string;
    current: number | null;
    baseline: number | null;
    delta: number | null;
  }[];
}
export function metricValue(value: unknown): string {
  return value === null || value === undefined
    ? '未评分'
    : typeof value === 'object'
      ? JSON.stringify(value)
      : String(value);
}
export function needsAttention(row: Record<string, unknown>): boolean {
  return (
    row.status === 'not_run' ||
    row.status === 'error' ||
    row.status === 'execution_error' ||
    row.status === 'degraded' ||
    row.strategy_complete === false ||
    row.hit_at_k === 0 ||
    row.recall_at_k === 0 ||
    row.hit_at_5 === 0 ||
    row.recall_at_5 === 0 ||
    row.outcome === 'execution_error' ||
    row.outcome === 'validation_rejected' ||
    (Array.isArray(row.validation_errors) && row.validation_errors.length > 0) ||
    Object.values((row.metrics as Record<string, unknown>) ?? {}).some(
      (v) => v === false || v === 0,
    )
  );
}
