// frontend/src/types/index.ts
export interface User {
  id: string;
  email: string;
  display_name: string | null;
}

export interface Destination {
  city: string;
  country: string;
  region?: string | null;
}

export interface DateRange {
  start_date: string;
  end_date: string;
}

export interface Preferences {
  interests: string[];
  budget_level: string;
  pace: string;
  accommodation_type?: string | null;
}

export interface KnowledgeEvidence {
  title?: string;
  publisher?: string;
  url?: string;
  excerpt?: string;
  official_updated_at?: string | null;
  fetched_at?: string;
  version?: string;
  [key: string]: unknown;
}

export interface TripItem {
  id: string;
  type: string;
  name: string;
  description: string;
  location: Record<string, unknown> | null;
  start_time: string | null;
  end_time: string | null;
  order: number;
  knowledge_evidence?: KnowledgeEvidence[];
  knowledge_unknowns?: string[];
}

export interface Day {
  id: string;
  day_number: number;
  date: string | null;
  items: TripItem[];
  /** 日级封面图（trip-cover-image）：地图服务图片地址，无图为 null/缺省。 */
  cover_image?: string | null;
}

// 行程状态：两态模型（conversation-native-ui D3），对齐后端 TripStatus 枚举。
// PLANNING = 规划中/方案未就绪；GENERATED = 已生成/可消费。
export type TripStatus = 'PLANNING' | 'GENERATED';

export type OperationState =
  | 'reserved' | 'dispatch_pending' | 'queued' | 'running' | 'suspect'
  | 'succeeded' | 'failed' | 'timed_out' | 'interrupted' | 'cancel_requested' | 'cancelled';

export interface RevisionScope {
  day_id?: string;
  day_number?: number;
  date?: string | null;
  period?: 'day' | 'morning' | 'afternoon' | 'evening';
  hotel_replacement?: boolean;
}

export interface ItineraryRevision {
  mode: 'partial' | 'full';
  state: 'accepted' | 'clarification';
  baseline_version_id?: string | null;
  scope?: RevisionScope | null;
}

export interface ItineraryVersion {
  id: string;
  trip_id: string;
  parent_version_id: string | null;
  sequence: number;
  snapshot: Pick<Trip, 'id' | 'destination' | 'date_range' | 'preferences' | 'days' | 'conversation_id' | 'created_at'>;
  change_kind: string;
  scope?: RevisionScope | null;
  change_summary: string;
  operation_id: string | null;
  run_id: string | null;
  created_at: string;
}

export interface ItineraryChange {
  kind: 'added' | 'removed' | 'replaced' | 'modified';
  day_id?: string;
  day_number?: number;
  date?: string | null;
  period?: RevisionScope['period'] | null;
  before: Record<string, unknown> | null;
  after: Record<string, unknown> | null;
  changed_fields: string[];
}

export interface ItineraryVersionDiff {
  from_version_id: string | null;
  to_version_id: string;
  baseline?: boolean;
  scope?: RevisionScope | null;
  changes: ItineraryChange[];
  derived_changes: { field: string; day_id?: string; item_id?: string; before: unknown; after: unknown }[];
}

export interface OperationStatus {
  revision?: ItineraryRevision | null;
  result_version_id?: string | null;
  no_change?: boolean;
  operation_id: string;
  state: OperationState;
  trip_id?: string | null;
  run_id?: string | null;
  error?: { code: string; message: string } | null;
}

export interface Trip {
  current_version_id?: string | null;
  published_run_id?: string | null;
  revision?: ItineraryRevision | null;
  operation_id?: string | null;
  run_id?: string | null;
  id: string;
  destination: Destination;
  date_range: DateRange;
  preferences: Preferences;
  status: TripStatus;
  days: Day[];
  // 必填：行程必须归属会话（trip-status-2state）。
  conversation_id: string;
  // 软删时间戳透传（后端已过滤）；非空表示已软删。
  deleted_at: string | null;
  // generation-hardening D4：行程创建时间，前端据此算「已等待 Xs」，
  // 取后端时间戳而非本地计时，刷新/重连后保持一致。
  created_at: string | null;
}

export interface CreateTripRequest {
  destination: Destination;
  date_range: DateRange;
  preferences: Preferences;
  // 必填（trip-status-2state）：缺失时 api 层在发出前拦截。
  conversation_id: string;
}

export interface ParsedRequirement {
  destination: Destination | null;
  date_range: DateRange | null;
  preferences: Preferences;
  travelers: string[];
  constraints: string[];
  must_visit: string[];
  missing_required: string[];
  intent: 'planning' | 'inquiry' | 'off_topic';
  action: 'supplement' | 'revise' | 'confirm';
}

export interface ParseRequirementRequest {
  text: string;
}

export interface ConversationTurn {
  revision?: ItineraryRevision | null;
  parsed: ParsedRequirement;
  user_message: ConversationMessage;
  assistant_message: ConversationMessage;
  trip: Trip | null;
}

export interface ConversationSummary {
  id: string;
  user_id: string;
  created_at: string;
  updated_at: string;
  title: string;
  has_user_message: boolean;
  // 关联行程标识；未关联为 null
  trip_id?: string | null;
  // 关联行程状态（PLANNING / GENERATED）；未关联为 null。
  // 侧边栏「已生成行程」标记以此判定，仅 GENERATED 才标记。
  trip_status?: string | null;
}

export interface ConversationMessage {
  id: string;
  role: 'user' | 'assistant';
  content: string;
  created_at: string;
  // 语义类型（conversation-native-ui D4）：普通对话消息为 undefined/null，
  // 生成失败消息为 'GENERATION_FAILED'。
  type?: 'GENERATION_FAILED' | null;
}

export interface ConversationDetail {
  active_operation_id?: string | null;
  id: string;
  user_id: string;
  created_at: string;
  updated_at: string;
  messages: ConversationMessage[];
  trip_id: string | null;
}

export class ApiError extends Error {
  status: number;
  code: string;

  constructor(
    message: string,
    status: number,
    code: string,
    public resetAt?: string,
    public retryAfter?: number,
    public operationId?: string,
    public runId?: string,
  ) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.code = code;
  }
}
