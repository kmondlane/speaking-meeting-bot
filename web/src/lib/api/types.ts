/**
 * Shapes of the Diadi backend's /talks API, as it sends them (snake_case).
 * They mirror the Pydantic models in app/diadi_models.py. Pages turn these
 * into the camelCase types in @/types/talk.
 */
import type {
  BalanceStatus,
  FacilitatorPersona,
  KeyAgreement,
  FacilitatorVoice,
  ParticipantRole,
  Platform,
  TalkStatus,
} from "@/types/talk";

export interface Participant {
  id: string;
  name: string;
  role: ParticipantRole;
  consented: boolean;
  /** When they agreed the call is recorded and transcribed; null until then. */
  recording_agreed_at?: string | null;
}

export interface FacilitatorConfig {
  persona: FacilitatorPersona;
  /** What the call is for; "disagreement" is the default. */
  kind?: "catch_up" | "decide" | "disagreement";
  /** How active it is: "lead" (the default) or "background". */
  activity?: "lead" | "background";
  /** The voice chosen for the call; none means the persona's own. */
  voice?: FacilitatorVoice | null;
  interrupt_authority: boolean;
  direct_inquiry: boolean;
  silence_detection: boolean;
  /** Person A and Person B instead of names, for the facilitator and summary. */
  anonymous_mode?: boolean;
  /** Live analysis, each switchable: room tone, tension alerts, speaking timer. */
  sentiment_analysis?: boolean;
  tension_alerts?: boolean;
  dialogue_equity?: boolean;
}

/** What a call keeps, chosen when it's set up. */
export interface RecordingChoice {
  keep: "transcript" | "sound" | "picture";
  /** How long; null is until the creator deletes it. */
  days: 7 | 30 | 90 | null;
}

/** What both people read before agreeing, as the server words it. */
export interface RecordingTerms {
  /** Sent back with the agreement: the choice and wording they read. */
  key: string;
  title: string;
  facts: string[];
  /** Copied with the meeting link. */
  link_line: string;
}

/** When Diadi may step in without being asked (core/step_in.py). */
export type StepInChoice = "insults" | "time" | "silence" | "balance" | "drift" | "lead";

/** When Diadi may step in, as you read it: your answer, never the other person's. */
export interface StepInView {
  /** Your answer; null until you give one. */
  mine: StepInChoice[] | null;
  /** What you both picked; empty until the call has started. */
  agreed: StepInChoice[];
  both_answered: boolean;
}

export interface TalkTranscript {
  status: "not_offered" | "waiting" | "kept" | "deleted" | "none";
  lines: { speaker: string; text: string }[];
  delete_on: string | null;
}

export interface Talk {
  id: string;
  title?: string;
  goal: string;
  relationship_context: string;
  partner_name: string;
  /** The creator's id for their partner; none on older calls. */
  partner_id?: string | null;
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
  /** Who agreed Diadi may link this talk with the pair's other talks. */
  /** In your talk list: whether you started it or were invited. */
  viewer_role?: ParticipantRole | null;
  remembered_by?: ParticipantRole[];
  /** While paused: who paused the facilitator. */
  paused_by?: ParticipantRole | null;
  /** While paused: who has asked to bring it back. It returns when both have. */
  resume_requested_by?: ParticipantRole[];
  /** None on calls set up before there was a choice. */
  recording?: RecordingChoice | null;
  recording_terms?: RecordingTerms | null;
  /** None on calls set up before both people were asked. */
  step_in_view?: StepInView | null;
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
  /** How long the call ran; null if unknown. */
  duration_minutes: number | null;
  consensus_summary: string;
  action_items: string[];
  /** Null when nothing measured who spoke. */
  balance: TalkBalanceMetrics | null;
  intervention_count: number;
  key_agreements: KeyAgreement[];
  /** It states known facts only. */
  fallback: boolean;
  /** AI wrote it from the call's transcript. */
  from_transcript: boolean;
  /** The summary from the transcript isn't ready yet; this one is facts only. */
  writing: boolean;
  /** An older one, written without hearing the call; its lists aren't counted. */
  unheard: boolean;
}

export interface CreateTalkRequest {
  goal: string;
  relationship_context: string;
  partner_name: string;
  /** Someone you've talked with before (an id from GET /partners). */
  partner_id?: string;
  /** Someone new, even if you've used this name before. */
  new_partner?: boolean;
  /** Your name, as your partner will see it on the invite. */
  creator_name?: string;
  facilitator?: FacilitatorConfig;
  duration_minutes?: number;
  scheduled_at?: string;
  platform?: Platform;
  meeting_url?: string;
  skip_consent?: boolean;
  /** Set up the talk an accepted request asked for: the talk it was asked from. */
  from_talk_id?: string;
  /** With from_talk_id: the accepted request. */
  from_request_id?: string;
  /** A goal you kept (GET /goals, stage saved) this talk is for. */
  from_goal_id?: string;
  /** What the call keeps; the server's default when left out. */
  recording?: RecordingChoice;
  /** When you let Diadi step in without being asked; no answer when left out. */
  step_in?: StepInChoice[];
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
  /** Needed to accept: they agree the call is recorded and transcribed. */
  recording_agreed?: boolean;
  /** The key of the recording terms they read. */
  agreed_to?: string;
  /** They also chose "Remember our calls" for this call. */
  remember?: boolean;
  /** When they let Diadi step in without being asked. */
  step_in?: StepInChoice[];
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
  event_url: string;
}

export interface PauseResumeResponse {
  status: TalkStatus;
  /** Who has asked to resume; the facilitator returns once both have. */
  resume_requested_by?: ParticipantRole[];
}

/** What became of a deleted call's recording at MeetingBaas. */
export interface DeleteTalkResponse {
  recording: "deleted" | "waiting" | "not_found" | "not_asked";
}

/** Recordings of calls you deleted that MeetingBaas hasn't confirmed deleting. */
export interface RecordingDeletions {
  waiting: number;
  not_found: number;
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

// Post-talk check-ins and relationship health (app/diadi_models.py)

export interface CheckInRequest {
  /** The partner sends the invite token from their link; the creator sends none. */
  invite_token?: string;
  felt_heard: number;
  understood: number;
  progress: number;
}

export interface CheckInResponse {
  talk_id: string;
  role: ParticipantRole;
  check_ins_recorded: number;
  /** Whether the person asking has checked in on this talk. */
  checked_in: boolean;
}

/** "not_shown": Diadi gives no status, because someone may be at risk. Its label
 * is "Needs a look", and it comes before every status. */
export type HealthStatus =
  | "flourishing"
  | "steady"
  | "needs_care"
  | "strained"
  | "too_early"
  | "not_shown";
export type HealthTrend = "improving" | "stable" | "declining" | "not_enough_data";
export type HealthReasonTone = "concern" | "positive" | "info";

export interface HealthReason {
  signal: string;
  tone: HealthReasonTone;
  message: string;
  /** Ids of the messages it rests on, in the health's `quotes`. */
  cites?: string[];
  id?: string;
  /** It cites messages, so saying it looks wrong stops it counting. */
  counts?: boolean;
  /** You said it doesn't look right; only noted. */
  noted?: boolean;
}

export interface HealthQuote {
  from_me: boolean;
  sent_at: string;
  text: string;
}

export interface RelationshipHealth {
  status: HealthStatus;
  label: string;
  trend: HealthTrend;
  reasons: HealthReason[];
  talks_considered: number;
  /** One plain line on why. */
  reason?: string | null;
  basis?: "chat" | "calls" | "chat_and_calls" | "none";
  /** Only the person asking sees it; the other person never does. */
  private?: boolean;
  drifting?: { since: string; last_at: string; usual_days: number } | null;
  /** The messages reasons cite. On one person's page only. */
  quotes?: Record<string, HealthQuote>;
  /** Reasons you said don't look right, which no longer count. */
  set_aside?: { id: string; message: string }[];
  status_noted?: boolean;
}

export interface PartnerTalk {
  id: string;
  title?: string | null;
  goal: string;
  status: TalkStatus;
  created_at: string;
  /** How many of the two checked in. Each person's answers stay private. */
  check_ins_recorded: number;
  balance_status?: BalanceStatus | null;
  escalations: number;
  agreements?: number | null;
  /** Both people agreed Diadi may link this talk. */
  remembered: boolean;
  open_follow_ups: number;
  /** Notes from your partner you haven't read yet. */
  unread_follow_ups: number;
  /** Whether you started this talk or were invited. */
  role?: ParticipantRole;
  /** Where to open it: /talks/{id}, or /invite/{token} for a talk you were invited to. */
  open_path?: string;
}

export interface PartnerSummary {
  id: string;
  name: string;
  relationship_context: string;
  talk_count: number;
  last_talk_at?: string | null;
  health: RelationshipHealth;
  /** You've turned on "Remember our talks" with this partner. */
  you_remember: boolean;
  /** Finished talks both of you agreed Diadi may link. */
  remembered_talks: number;
  /** Notes from this partner you haven't read yet, across talks. */
  unread_follow_ups: number;
  /** Whether you started your latest talk with them or were invited. */
  role?: ParticipantRole;
  /** How you'd describe the bond ("Family", "Friend", ...). */
  tags: string[];
  /** "talk" (known from talks only), "manual" (you added them) or "whatsapp_import". */
  source: "talk" | "manual" | "whatsapp_import";
  /** GET /partners/{id}/photo has a picture. */
  has_photo: boolean;
  /** relationship_context and tags are Diadi's guess from your chat, for you to check. */
  relationship_suggested: boolean;
}

/** How you'd describe the bond, in your own words. */
export interface PartnerDescribeRequest {
  relationship_context: string;
  tags: string[];
}

/** What you call someone you added. Only you see it. */
export interface PartnerRenameRequest {
  name: string;
}

/** Someone you add yourself, before any talk. */
export interface PartnerCreateRequest {
  name: string;
  relationship_context?: string;
  tags?: string[];
}

export interface PartnerDetail extends PartnerSummary {
  talks: PartnerTalk[];
}

export interface PartnerListResponse {
  partners: PartnerSummary[];
}

// "Remember our talks": cross-session memory, opt-in for both people

export interface RememberRequest {
  invite_token?: string;
  remember: boolean;
}

export interface RememberResponse {
  talk_id: string;
  role: ParticipantRole;
  remembered_by: ParticipantRole[];
}

export interface PartnerRememberResponse {
  partner_id: string;
  remember: boolean;
  talks_updated: number;
}

// Follow-ups on agreements (async messaging between talks)

export type FollowUpStatus = "open" | "done" | "needs_change";

export interface FollowUpMessage {
  role: ParticipantRole;
  text?: string | null;
  status?: FollowUpStatus | null;
  created_at: string;
  /** "whatsapp" when it was written in the pair's WhatsApp chat. */
  via?: "whatsapp" | null;
}

export interface FollowUp {
  id: string;
  /** "whatsapp" is the pair's WhatsApp chat thread: notes only, no status. */
  kind: "agreement" | "action" | "whatsapp";
  title: string;
  detail?: string | null;
  status: FollowUpStatus;
  /** Who wrote it down; null when it came from the summary. */
  added_by?: ParticipantRole | null;
  messages: FollowUpMessage[];
  /** From a summary written without hearing the call, untouched: not counted. */
  unheard?: boolean;
}

export type TalkRequestStatus = "open" | "accepted" | "declined" | "withdrawn" | "scheduled";

/** One person asking the other for the next talk. Both see the same request. */
export interface TalkRequest {
  id: string;
  from_role: ParticipantRole;
  goal: string;
  note?: string | null;
  /** Suggested start times (ISO8601), up to 3. */
  times: string[];
  status: TalkRequestStatus;
  chosen_time?: string | null;
  reply?: string | null;
  next_talk_id?: string | null;
  created_at: string;
  updated_at: string;
}

export interface TalkRequestListResponse {
  talk_id: string;
  role: ParticipantRole;
  /** The talk has ended, so either person can ask for the next one. */
  can_ask: boolean;
  requests: TalkRequest[];
}

export interface TalkRequestCreate {
  invite_token?: string;
  goal: string;
  note?: string;
  times?: string[];
}

export interface TalkRequestAnswer {
  invite_token?: string;
  action: "accept" | "decline" | "withdraw";
  time?: string;
  reply?: string;
}

export interface FollowUpListResponse {
  talk_id: string;
  /** False when no summary's agreements have been read in. */
  ready: boolean;
  /** Diadi keeps a transcript of this call. */
  words_kept?: boolean;
  follow_ups: FollowUp[];
  /** Who is reading: the creator, or the partner on their invite link. */
  role: ParticipantRole;
  /** Notes from the other person you haven't read yet. */
  unread: number;
  /** You get an email when the other person adds a note. */
  email_notices: boolean;
  /** This Diadi can send email. */
  email_available: boolean;
}

export interface NotifyRequest {
  invite_token?: string;
  /** Where to send notices; leave out to stop them. */
  email?: string;
}

export interface NotifyResponse {
  talk_id: string;
  role: ParticipantRole;
  email_notices: boolean;
}

export interface FollowUpPostRequest {
  invite_token?: string;
  text?: string;
  status?: FollowUpStatus;
}

// Accounts: sign in with an emailed link

export interface SignInRequest {
  email: string;
  name?: string;
  /** App path to come back to after signing in. */
  next?: string;
}

export interface SignInResponse {
  sent: boolean;
  /** Local development only, when the server has no email provider. */
  dev_link?: string | null;
}

export interface AccountResponse {
  signed_in: boolean;
  email?: string | null;
  name?: string | null;
  sign_in_available: boolean;
  next?: string | null;
  /** This link confirmed a new email address for the account. */
  email_changed?: boolean;
  /** An emailed link was opened here just now, as deleting the account or
   * changing its email needs. */
  recent?: boolean;
  /** Not signed in, but this browser has calls, people or notes of its own. */
  keeps_here?: boolean;
}

/** What deleting the account would leave at MeetingBaas. */
export interface AccountRecordingsResponse {
  not_asked: number;
}

export interface LinkPreviewResponse {
  email: string;
  kind: "sign_in" | "email_change";
  /** This browser is the one that asked for the link. */
  same_browser: boolean;
}

export interface ClaimResponse {
  talk_id: string;
  claimed: boolean;
}

// =============================================================================
// Talk preparation: shared files and private preparation
// =============================================================================

export type TalkFileVisibility = "shared" | "private";
export type TalkFileKind = "text" | "audio" | "pdf" | "image";

export interface TalkFileInfo {
  id: string;
  owner_role: ParticipantRole;
  visibility: TalkFileVisibility;
  name: string;
  content_type: string;
  kind: TalkFileKind;
  size: number;
  created_at: string;
  /** Whether you added it. */
  mine: boolean;
}

export interface TalkFileListResponse {
  talk_id: string;
  role: ParticipantRole;
  files: TalkFileInfo[];
  max_bytes: number;
}

export interface PrepNote {
  talk_id: string;
  role: ParticipantRole;
  text: string;
  updated_at?: string | null;
}

// WhatsApp sync between talks (docs/diadi-whatsapp.md)

export type WhatsAppState = "off" | "not_joined" | "confirm" | "waiting" | "chat_created" | "busy" | "trouble";

export interface WhatsAppPerson {
  name: string;
  opted_in: boolean;
  /** The last 3 digits of your own number; never shown for the other person. */
  number_ending?: string | null;
  /** WhatsApp wouldn't add them, so Diadi sent them the invite link. */
  invite_sent: boolean;
}

export interface WhatsAppStatus {
  /** False when this Diadi doesn't sync with WhatsApp: show nothing. */
  enabled: boolean;
  talk_id: string;
  role: ParticipantRole;
  state: WhatsAppState;
  /** The invited partner can join once they've accepted the invitation. */
  can_join: boolean;
  /** Set while your own number waits to be confirmed: send this from it. */
  proof?: { text: string; link: string; number: string } | null;
  you: WhatsAppPerson;
  other: WhatsAppPerson;
}

export interface WhatsAppJoinRequest {
  invite_token?: string;
  phone: string;
  consent: boolean;
}

export interface WhatsAppDeploymentStatus {
  state: "off" | "linked" | "not_linked" | "unreachable";
}

/** This Diadi's WhatsApp link, for the account page's Integrations card. */
export interface WhatsAppLink {
  state: "off" | "linked" | "scan_qr" | "starting" | "stopped" | "failed" | "unreachable";
  /** Whether this account may link a phone (this Diadi's owner). */
  can_link: boolean;
  /** Whether chat exports can be added here. */
  can_export: boolean;
  /** Last 4 digits of the linked number, owner only. */
  phone_ending: string | null;
  /** The linked account's WhatsApp name, owner only. */
  name: string | null;
}

/** A one-to-one chat on the linked phone you could bring in. */
export interface WhatsAppChatChoice {
  chat_id: string;
  name: string;
  /** Last message, ISO 8601. */
  last_at: string | null;
  /** Already brought in as this partner. */
  partner_id: string | null;
}

export interface WhatsAppChatList {
  chats: WhatsAppChatChoice[];
  phone_ending: string | null;
}

/** Someone saved in the linked phone's contacts you could add. */
export interface WhatsAppContactChoice {
  chat_id: string;
  /** The same person's other WhatsApp id, when known: a chat may use it. */
  other_id: string | null;
  name: string;
  /** Already brought in as this partner. */
  partner_id: string | null;
}

export interface WhatsAppContactList {
  contacts: WhatsAppContactChoice[];
}

/** Bringing one person in: how far it got. */
export interface WhatsAppImportItem {
  partner_id: string;
  name: string;
  status: "queued" | "reading" | "done" | "failed";
  messages: number;
  /** How far back WhatsApp gave. */
  oldest_at: string | null;
  newest_at: string | null;
  /**
   * Diadi's read of the chat, which starts by itself once the chat is in.
   * Null while the chat is still being brought in; "off" and "no_model"
   * when this Diadi doesn't read chats.
   */
  read: "reading" | "ready" | "failed" | "too_few" | "off" | "no_model" | null;
}

export interface WhatsAppImportStatus {
  people: WhatsAppImportItem[];
  /** Right after bringing people in: their partner ids, in the order picked. */
  picked?: string[];
  /** Which of those were in Diadi before. */
  already_in?: string[];
}

/** What Diadi keeps of one person's chat with you. */
export interface ChatHistory {
  /** Bringing chats in is on and has a key. */
  enabled: boolean;
  /** Brought in from the linked WhatsApp, which can sync again. */
  from_phone: boolean;
  /** You may sync again from the linked phone now. */
  can_sync: boolean;
  /** Diadi keeps this chat current by itself, as you two write. */
  live: boolean;
  status: "queued" | "reading" | "done" | "failed" | null;
  messages: number;
  oldest_at: string | null;
  newest_at: string | null;
  /** When it last finished. */
  synced_at: string | null;
  /** When a chat export was last added. */
  exported_at: string | null;
  /** The latest kept message, shortened; only you see it. */
  latest_text: string | null;
  latest_from_me: boolean | null;
  latest_at: string | null;
}

/** The kinds of file a message can hold; "other" is one Diadi can't name. */
export type MediaKind = "image" | "video" | "voice" | "sticker" | "document" | "other";

/** What one of you sent, counted. Diadi never opens a file. */
export type SharedCounts = Record<MediaKind | "reactions", number>;

export interface ChatShared {
  from_you: SharedCounts;
  from_them: SharedCounts;
  /** Each day with any, newest first, in the reader's own calendar. */
  days: { date: string; from_you: SharedCounts; from_them: SharedCounts }[];
}

export interface ChatExportResult {
  /** Messages that weren't kept already. */
  added: number;
  history: ChatHistory;
}


// Your profile and settings, from real counts
export interface ProfileCounts {
  talks_held: number;
  minutes_talked: number;
  people: number;
  agreements: number;
  follow_ups_done: number;
  coming_up: number;
}

export interface ProfileTalk {
  talk_id: string;
  goal: string;
  other_name: string;
  status: string;
  when: string;
  role: "creator" | "invitee";
  invite_token: string | null;
}

export interface Profile {
  signed_in: boolean;
  name: string | null;
  email: string | null;
  member_since: string | null;
  counts: ProfileCounts;
  active: ProfileTalk[];
  recent: ProfileTalk[];
}

export interface Preferences {
  facilitator: "neutral_mediator" | "deep_empath" | "decision_catalyst" | null;
}

export interface WeeklyNote {
  /** False where this server can't send it, or nobody is signed in. */
  available: boolean;
  on: boolean;
  time_zone: string | null;
  example: { subject: string; text: string };
}

// ---------------------------------------------------------------------------
// Goals: every talk's goal, and what came of it
// ---------------------------------------------------------------------------

export interface GoalStep {
  id: string;
  kind: string;
  title: string;
  status: "open" | "done" | "needs_change" | string;
  unheard?: boolean;
}

export type GoalStage = "setting_up" | "live" | "follow_up" | "done" | "asked" | "saved";

export interface GoalItem {
  id: string;
  goal: string;
  partner_id: string;
  partner_name: string;
  stage: GoalStage;
  talk_status?: string | null;
  when: string;
  scheduled_at?: string | null;
  open_path: string;
  talk_id?: string | null;
  invite_token?: string | null;
  steps: GoalStep[];
  steps_done: number;
  asked_by_you?: boolean | null;
}

/** A goal Diadi proposes with someone you have no open goal with. Only you see it. */
export interface GoalProposal {
  id: string;
  partner_id: string;
  partner_name: string;
  goal: string;
  why: string;
  source: "talk" | "chat";
  /** From a chat: the messages it comes from. */
  quotes: CitedMessage[];
  /** From a talk: when it was, and where to open it. */
  talk_at?: string | null;
  talk_path?: string | null;
}

export interface GoalList {
  goals: GoalItem[];
  proposals: GoalProposal[];
}

/** One thing that needs your attention with someone. Only you see it. */
export interface ComingUpItem {
  id: string;
  /** "safety": someone in that chat may not be safe. It only leads to their page. */
  type: "date" | "call" | "unsettled" | "drifting" | "open_thread" | "insight" | "safety";
  /** For an open thread: their message, a call they asked for, or your goal. */
  kind?: "message" | "request" | "goal" | null;
  partner_id: string;
  partner_name: string;
  has_photo: boolean;
  /** False for someone you only know from a call. */
  can_write: boolean;
  title?: string | null;
  at?: string | null;
  /** YYYY-MM-DD, a day in your own calendar. */
  date?: string | null;
  yearly: boolean;
  stage?: GoalStage | null;
  talk_status?: string | null;
  open_path?: string | null;
  last_at?: string | null;
  /** The usual number of days between times you two are in touch: how long is
   * long, for a quiet stretch, and a message's place in the feed. */
  usual_days?: number | null;
  by?: "contact" | "call" | null;
  /** Where a tense exchange isn't settled: how things stand, and the plain
   * reason for it, as on the person's page. */
  status?: HealthStatus | null;
  status_label?: string | null;
  reason?: string | null;
  suggestion_id?: string | null;
  way?: StepWay | null;
  /** Their unanswered message asks something of you about today. */
  today?: boolean;
  /** When today is over for you; it leaves the list then. */
  ends_at?: string | null;
}

/** One day you were in touch with someone. Days with nothing aren't listed. */
export interface ActivityDay {
  /** YYYY-MM-DD, in the reader's own calendar. */
  date: string;
  messages: number;
  /** How many of the messages held a photo or another file, by kind. */
  media: Partial<Record<MediaKind, number>>;
  reactions: number;
  calls: number;
  /**
   * How things stood with the people you were in touch with that day, on
   * average. Null when Diadi can't say.
   */
  tone: DayTone | null;
  /** How many of them stood at each status that day. */
  standing: Partial<Record<DayTone, number>>;
}

export type DayTone = Extract<HealthStatus, "strained" | "needs_care" | "steady" | "flourishing">;

export interface Activity {
  days: ActivityDay[];
}

/** Someone you added, and where they stand for a holiday. */
export interface OccasionPerson {
  partner_id: string;
  name: string;
  has_photo: boolean;
  tags: string[];
  /** You wished them well: seen in your chat, or marked by you. */
  said: boolean;
  said_by: "message" | "you" | null;
  said_at: string | null;
  wished_you_at: string | null;
  /** They wished you well and you haven't written or reacted since. */
  waiting: boolean;
  /** You left them out. */
  skipped: boolean;
}

export type OccasionMark = "said" | "not_said" | "skipped";

/** A holiday whose page is open now. */
export interface OccasionSummary {
  /** The holiday and its year: "christmas-2026". */
  id: string;
  name: string;
  /** As in "you wished them a merry Christmas". */
  wish: string;
  /** To choose from, for a message today. */
  greetings: string[];
  people_count: number;
  said_count: number;
  waiting_count: number;
}

export interface OccasionPage extends OccasionSummary {
  people: OccasionPerson[];
}

export interface ComingUp {
  items: ComingUpItem[];
}

/** A talk file on the partner page: shared with both of you, or yours. */
export interface Artifact extends TalkFileInfo {
  talk_id: string;
  talk_title: string;
}

export interface PartnerArtifacts {
  partner_id: string;
  name: string;
  files: Artifact[];
}

export interface ArtifactsByPerson {
  people: PartnerArtifacts[];
}


// ---------------------------------------------------------------------------
// What Diadi makes of a chat (only the person who brought it in sees it)
// ---------------------------------------------------------------------------

export interface CitedMessage {
  from_me: boolean;
  sent_at: string;
  /** Null only around a suggested message, for one that touches on health or
   * anything else Diadi keeps out: who wrote then, not what. */
  text: string | null;
}

export type StepWay = "message" | "call";

export interface AnalysisPoint {
  /** On the insight: to say it doesn't look right. */
  id?: string | null;
  title?: string | null;
  text?: string | null;
  why?: string | null;
  goal?: string | null;
  /** On a next step or a goal: the way that suits it, when the read says. */
  way?: StepWay | null;
  /** Ids of the messages it comes from; their text is in `quotes`. */
  cites: string[];
}

export interface ChatCounts {
  messages: number;
  from_you: number;
  from_them: number;
  first_at?: string | null;
  last_at?: string | null;
  you_started: number;
  they_started: number;
  your_reply_minutes?: number | null;
  their_reply_minutes?: number | null;
}

export type ChatAnalysisStatus = "off" | "no_model" | "too_few" | "reading" | "ready" | "failed";

export interface ChatAnalysis {
  status: ChatAnalysisStatus;
  updating: boolean;
  current: boolean;
  analysed_at?: string | null;
  /** The model that read it, for someone chosen to try another one with. */
  read_by?: string | null;
  messages_read?: number | null;
  /** Too few messages to say anything about the two of you yet. */
  early?: boolean;
  /** Most of the chat is in a language Diadi can't check: held back as when early. */
  uncovered?: boolean;
  insight?: AnalysisPoint | null;
  focus?: AnalysisPoint | null;
  next_steps: AnalysisPoint[];
  summary?: AnalysisPoint | null;
  proposed_goal?: AnalysisPoint | null;
  moments: AnalysisPoint[];
  /** Things to remember about them, from the chat. */
  keep_in_mind: KeepInMindPoint[];
  /** What can help you get on with them, from the chat. */
  getting_on: GettingOnPoint[];
  /** Dates mentioned in the chat: still to come, or yearly. */
  dates: KeepInMindDate[];
  counts?: ChatCounts | null;
  quotes: Record<string, CitedMessage>;
  /** Messages Diadi suggests you send next, most useful first. */
  suggestions: MessageSuggestion[];
  /** Suggested messages are on for this Diadi. */
  drafts: boolean;
  /** The last exchange is an argument still going: only mending and asking to talk. */
  heated: boolean;
  /** The chat shows someone may be at risk: Diadi suggests nothing. */
  safety: boolean;
  /** With `safety`: the messages that raised it. Empty when
   * Diadi can't say which they were. */
  raised_by?: string[];
  /** Those with the messages around them, oldest first. */
  raised_around?: string[];
  /** What they say, whole, also where it touches on health or anything else Diadi
   * keeps out elsewhere. For their own page alone: show it nowhere else. */
  raised_quotes?: Record<string, CitedMessage>;
  /** You've written since the read, so its suggestions are put away. */
  wrote_since: boolean;
  /** You asked Diadi not to suggest messages for this person. */
  muted: boolean;
}

export interface KeepInMindPoint {
  id: string;
  text: string;
  cites: string[];
}

/** Went down well, bothered them, how they like to be in touch, or not settled. */
export interface GettingOnPoint extends KeepInMindPoint {
  kind: "works" | "careful" | "reach" | "open";
}

/** A date from your chat. For a yearly one only the day and month count. */
export interface KeepInMindDate {
  id: string;
  title: string;
  /** YYYY-MM-DD */
  date: string;
  yearly: boolean;
  cites: string[];
}

/** What you write for a note, or a link with a few words or none. */
export interface NoteWords {
  text: string;
  url: string | null;
}

/** Your own note or link about someone. Only you see it. */
export interface PartnerNote extends NoteWords {
  id: string;
  created_at: string;
  updated_at: string;
}

export interface PartnerNotes {
  notes: PartnerNote[];
}

export type SuggestionKind =
  | "reply"
  | "thanks"
  | "follow_through"
  | "reach_out"
  | "repair"
  | "ask_talk";

/** A message Diadi suggests you send. Only you see it; only you can send it. */
export interface MessageSuggestion {
  id: string;
  kind: SuggestionKind;
  /** What was said and when. Never a guess at feelings. */
  reason: string;
  draft: string;
  /** For repair and ask_talk: a goal for the talk. */
  goal?: string | null;
  cites: string[];
  /** Id of the message it answers (its text is in `quotes`), to send as a reply. */
  reply_to?: string | null;
  /** The stretch of conversation it comes from, both sides, oldest first,
   * cited messages included; their text is in `quotes`. */
  around?: string[];
}

export type DismissWhy = "wrong" | "not_now" | "not_diadis_business";

/** A suggestion a message is about: one it was started from, and is still about
 * after changes to it (`in_box`), or a topic switched on for it to take up. */
export interface StartedFrom {
  id: string;
  cites: string[];
  in_box: boolean;
}

/** What a message goes with: what it is about, the message of theirs it
 * answers, and the suggestions it was started from. */
export interface MessageAbout {
  about?: string;
  reply_to?: string | null;
  started_from?: StartedFrom[];
}

/** A message changed the way you asked. "unchanged": not without saying
 * something nobody said. "help": someone may be at risk. */
export interface MessageChanged {
  status: "ready" | "no_model" | "failed" | "unchanged" | "help";
  text?: string | null;
}

/** Messages saying what you asked to say. Nothing is kept. */
export interface MessageDrafts {
  /** "help": your words or the chat show someone may be at risk. */
  status: "ready" | "no_model" | "failed" | "help";
  uses_chat: boolean;
  drafts: { text: string; why: string; reply_to?: string | null; cites: string[]; around?: string[] }[];
  /** Set when there was nothing specific to write from: what to add. */
  missing?: string | null;
  /** What was drafted said something nothing shows, or was for a day gone by, and `missing` asks about it. */
  unsure?: boolean;
  /** You had written the message, and nothing in it needed putting right. */
  as_it_is?: boolean;
  /** The messages the drafts answer or were made from, by id. */
  quotes: Record<string, CitedMessage>;
  /** Set when this goes better out loud: the drafts then ask for a talk. */
  live: { reason: string; goal: string } | null;
}

/** Messages for a holiday, to choose from. */
export interface OccasionDrafts extends MessageDrafts {
  /** Nothing was drafted, for a reason that isn't said on screen. */
  held_back: boolean;
}

export interface SuggestionCounts {
  copied: number;
  opened: number;
  dismissed: number;
}

/** One kept chat in a line, for People. Only you see it. */
export interface ChatGlance {
  partner_id: string;
  /** null while the chat is still being brought in. */
  read: "reading" | "ready" | "failed" | "too_few" | "off" | "no_model" | null;
  insight?: string | null;
  next_step?: { title: string; goal?: string | null; way?: StepWay | null } | null;
  /** The first message Diadi suggests sending, without its draft. */
  suggestion?: { id: string; kind: SuggestionKind; reason: string } | null;
  /** The chat shows someone may be at risk: Diadi recommends nothing. */
  safety: boolean;
  messages: number;
  newest_at?: string | null;
}

export interface ChatGlances {
  people: ChatGlance[];
}

/** An opaque mark that moves when anything behind a status changes. */
export interface PeopleChanges {
  stamp: string;
}

export interface JourneyPoint {
  talk_id: string;
  created_at: string;
  title: string;
  status: HealthStatus;
  label: string;
  open_path: string;
}

/** A call this person made to you on WhatsApp; answered or not isn't known. */
export interface WhatsAppCall {
  at: string;
  video: boolean;
}

export interface PartnerJourney {
  partner_id: string;
  name: string;
  points: JourneyPoint[];
  /** Only you see these. */
  whatsapp_calls: WhatsAppCall[];
}

// Getting ready for a talk (only the asker sees these)
export interface FrictionPoint {
  title: string;
  text: string;
  try_saying: string;
  cites: string[];
}

export interface CitedText {
  text: string;
  cites: string[];
}

/** status: ready, no_model or failed. */
export interface TalkFriction {
  status: "ready" | "no_model" | "failed";
  uses_chat: boolean;
  messages_read: number;
  points: FrictionPoint[];
  motivators: CitedText[];
  watch_for: CitedText[];
  quotes: Record<string, CitedMessage>;
}

export interface OpeningLine {
  text: string;
  why: string;
}

export interface TalkOpeners {
  status: "ready" | "no_model" | "failed";
  lines: OpeningLine[];
}

export type ToneLevelWord = "strong" | "fine" | "needs_care";

export interface ToneLevel {
  level: ToneLevelWord;
  note: string;
}

export interface ToneCheck {
  status: "ready" | "no_model" | "failed";
  clarity: ToneLevel | null;
  directness: ToneLevel | null;
  warmth: ToneLevel | null;
  refinement: { quote: string; instead: string; why: string } | null;
}

// Rehearsal: Diadi plays the other person (never kept)
export type RehearsalStyle = "guarded" | "pushes_back" | "open" | "worried";
export type RehearsalMode = "opening" | "hard_moment" | "agreement";
export type RehearsalGuidance = "off" | "light" | "more";

export interface RehearsalTurn {
  from: "you" | "them";
  text: string;
}

export interface RehearsalReply {
  status: "ready" | "no_model" | "failed";
  uses_chat: boolean;
  reply: string | null;
  note: string | null;
}

/** Someone whose chat Diadi keeps, on the Manage sync page. */
export interface ManagedPerson {
  partner_id: string;
  name: string;
  from_phone: boolean;
  status: "queued" | "reading" | "done" | "failed" | null;
  messages: number;
  oldest_at: string | null;
  synced_at: string | null;
}

/** Everything kept from WhatsApp for this account, and how. */
export interface ManageSync {
  enabled: boolean;
  /** This account may link the phone. */
  can_link: boolean;
  /** Always false for an account that may not link. */
  linked: boolean;
  /** This account may read the linked phone. */
  can_sync: boolean;
  /** Chats from the linked phone are kept current by themselves. */
  live: boolean;
  /** Last 4 digits, owner only. */
  phone_ending: string | null;
  people: ManagedPerson[];
  /** Words whose messages aren't kept. */
  words: string[];
  max_words: number;
}

export interface WordsSaved {
  words: string[];
  /** Kept messages deleted because of the words. */
  removed: number;
}


/** One of the last messages in a kept chat, beside a message you're writing.
 * `text` is null when it touches on health or anything else Diadi leaves out
 * of what it shows. */
export interface LatestMessage {
  message_id: string;
  from_me: boolean;
  sent_at: string;
  text: string | null;
}

/** What helps in writing to someone you added. Only you see it. The status
 * comes with the person and what to keep in mind with the read. */
export interface WriteContext {
  chat: "none" | "kept";
  /** Their number in digits, or null when Diadi doesn't know it. */
  whatsapp_number: string | null;
  /** The read shows someone may be at risk: nothing is recommended. */
  at_risk: boolean;
  /** Why an ordinary phone call might help now: it's been quieter than usual,
   * or a tense exchange wasn't settled. Only with their number; never where
   * someone may be at risk or suggestions are muted. */
  ring?: "quiet" | "tense" | null;
  /** Chosen to try another model with: what you change in its messages is kept. */
  trying?: boolean;
  messages: LatestMessage[];
  coming_up: ComingUpItem[];
  goals: GoalItem[];
}

/** A message as Diadi put it in the box, and as it left the box. */
export interface DraftChange {
  wrote: string;
  used: string;
  how: "copied" | "opened";
}

export interface DraftChanges {
  changes: (DraftChange & { id: string; at: string; model: string })[];
}

/** Something you could say, from your chat: what to bring up, a first line
 * in your own words there, and why. Always from messages it cites. */
export interface WriteIdea {
  id: string;
  kind: SuggestionKind;
  title: string;
  opener: string;
  why: string;
  cites: string[];
  reply_to?: string | null;
  /** The stretch of conversation it comes from, both sides, oldest first,
   * cited messages included; their text is in `quotes`. */
  around?: string[];
}

export type WriteIdeasStatus =
  | "ready"
  | "off"
  | "no_chat"
  | "reading"
  | "not_shown"
  | "muted"
  | "no_model"
  | "failed";

export interface WriteIdeas {
  status: WriteIdeasStatus;
  heated: boolean;
  ideas: WriteIdea[];
  quotes: Record<string, CitedMessage>;
}
