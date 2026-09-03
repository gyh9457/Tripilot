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

export interface TripItem {
  id: string;
  type: string;
  name: string;
  description: string;
  location: Record<string, unknown> | null;
  start_time: string | null;
  end_time: string | null;
  order: number;
}

export interface Day {
  id: string;
  day_number: number;
  date: string | null;
  items: TripItem[];
}

export interface Trip {
  id: string;
  destination: Destination;
  date_range: DateRange;
  preferences: Preferences;
  status: string;
  days: Day[];
}

export interface CreateTripRequest {
  destination: Destination;
  date_range: DateRange;
  preferences: Preferences;
  conversation_id?: string;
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
  history?: ParsedRequirement | null;
}

export interface UpdateTripRequest {
  status?: string;
  days?: Day[];
}

export interface ConversationSummary {
  id: string;
  user_id: string;
  created_at: string;
  updated_at: string;
  title: string;
}

export interface ConversationMessage {
  id: string;
  role: 'user' | 'assistant';
  content: string;
  created_at: string;
}

export interface ConversationDetail {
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

  constructor(message: string, status: number, code: string) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.code = code;
  }
}
