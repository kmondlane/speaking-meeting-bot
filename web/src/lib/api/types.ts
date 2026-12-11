/**
 * Shapes of the Diadi backend's /talks API, as it sends them (snake_case).
 * They mirror the Pydantic models in app/diadi_models.py. Pages turn these
 * into the camelCase types in @/types/talk.
 */
import type {
  BalanceStatus,
  FacilitatorPersona,
  KeyAgreement,
  ParticipantRole,
  Platform,
  TalkStatus,
} from "@/types/talk";

export interface Participant {
  id: string;
  name: string;
  role: ParticipantRole;
  consented: boolean;
}

export interface FacilitatorConfig {
  persona: FacilitatorPersona;
  interrupt_authority: boolean;
  direct_inquiry: boolean;
  silence_detection: boolean;
}

export interface Talk {
  id: string;
  title?: string;
  goal: string;
  relationship_context: string;
  partner_name: string;
  platform: Platform;
  meeting_url?: string;
  duration_minutes: number;
  scheduled_at?: string;
  status: TalkStatus;
  participants: Participant[];
  facilitator: FacilitatorConfig;
  created_at: string;
  invite_token: string;
  bot_id?: string;
  client_id?: string;
}

export interface ParticipantBalance {
  id: string;
  name: string;
  percentage: number;
}

export interface TalkBalanceMetrics {
  participant_a: ParticipantBalance;
  participant_b: ParticipantBalance;
  status: BalanceStatus;
}

export interface TalkSummary {
  talk_id: string;
  duration_minutes: number;
  consensus_summary: string;
  action_items: string[];
  balance: TalkBalanceMetrics;
  intervention_count: number;
  key_agreements: KeyAgreement[];
}

export interface CreateTalkRequest {
  goal: string;
  relationship_context: string;
  partner_name: string;
  facilitator?: FacilitatorConfig;
  duration_minutes?: number;
  scheduled_at?: string;
  platform?: Platform;
  meeting_url?: string;
  skip_consent?: boolean;
}

export interface CreateTalkResponse {
  id: string;
  /** Older name for `id`; kept so callers that read either still work. */
  talk_id?: string;
  status: TalkStatus;
  invite_link: string;
  invite_token: string;
}

export interface ConsentRequest {
  invite_token: string;
  invitee_name: string;
  consented: boolean;
}

export interface ConsentResponse {
  status: TalkStatus;
  participants: Participant[];
}

export interface StartTalkRequest {
  meeting_url?: string;
}

export interface StartTalkResponse {
  status: TalkStatus;
  bot_id: string;
  client_id: string;
  event_url: string;
}

export interface PauseResumeResponse {
  status: TalkStatus;
}

export interface EndTalkResponse {
  status: TalkStatus;
  summary_available: boolean;
}

export interface ListTalksParams {
  status?: TalkStatus;
  limit?: number;
  offset?: number;
}

export interface TalkListResponse {
  talks: Talk[];
  total: number;
  hasMore: boolean;
}
