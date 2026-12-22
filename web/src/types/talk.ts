/**
 * Talk-related types for frontend components.
 * Uses camelCase naming convention for TypeScript/React.
 *
 * Note: API response types in lib/api/types.ts use snake_case
 * to match the backend. Use transformation utilities to convert.
 */

// =============================================================================
// Enums / Literals
// =============================================================================

export type TalkStatus =
  | 'draft'
  | 'pending_consent'
  | 'ready'
  | 'in_progress'
  | 'paused'
  | 'ended'
  | 'archived';

export type Platform = 'zoom' | 'meet' | 'teams' | 'diadi';

export type FacilitatorPersona =
  | 'neutral_mediator'
  | 'deep_empath'
  | 'decision_catalyst';

export type ParticipantRole = 'creator' | 'invitee';

// =============================================================================
// Core Models
// =============================================================================

export interface Participant {
  id: string;
  name: string;
  role: ParticipantRole;
  consented: boolean;
  /** They agreed that the call is recorded and transcribed. */
  recordingAgreed?: boolean;
}

/** How active the facilitator is: it leads, or it stays in the background. */
export type FacilitatorActivity = "lead" | "background";

/** Voices to choose from (config/cartesia_voices.py CHOICES). */
export type FacilitatorVoice = "jacqueline" | "saira" | "ailsa" | "ronan" | "marvin" | "alfie";

export interface FacilitatorConfig {
  persona: FacilitatorPersona;
  /** Chosen for each call; the persona's own voice when unset. */
  voice?: FacilitatorVoice;
  /** Chosen for each call; "lead" when unset. */
  activity?: FacilitatorActivity;
  interruptAuthority: boolean;
  directInquiry: boolean;
  silenceDetection: boolean;
  anonymousMode?: boolean;
  sentimentAnalysis?: boolean;
  tensionAlerts?: boolean;
  dialogueEquity?: boolean;
}

export interface Talk {
  id: string;
  title?: string;
  goal: string;
  relationshipContext: string;
  /** The name the creator gave their partner, before the partner gives their own. */
  partnerName?: string;
  /** The creator's id for their partner; none on older calls. */
  partnerId?: string;
  platform: Platform;
  meetingUrl?: string;
  durationMinutes: number;
  scheduledAt?: string;
  status: TalkStatus;
  participants: Participant[];
  facilitator: FacilitatorConfig;
  createdAt: string;
  inviteToken: string;
  botId?: string;
  clientId?: string;
  /** Who agreed Diadi may link this talk with the pair's other talks. */
  rememberedBy?: ParticipantRole[];
  /** In your talk list: whether you started it or were invited. */
  viewerRole?: ParticipantRole;
}

/** Where you open a talk: invited talks open through their invite link. */
export function talkHref(talk: Pick<Talk, "id" | "inviteToken" | "viewerRole">): string {
  return talk.viewerRole === "invitee" ? `/invite/${talk.inviteToken}` : `/talks/${talk.id}`;
}

/** The other person in the talk, as you know them. */
export function otherPersonName(talk: Pick<Talk, "participants" | "viewerRole">): string | undefined {
  const role: ParticipantRole = talk.viewerRole === "invitee" ? "creator" : "invitee";
  return talk.participants.find((p) => p.role === role)?.name;
}

/**
 * The other person's id among your people, for their picture. Only for a call
 * you started: the id on one you were invited to is its creator's for you.
 */
export function otherPersonId(talk: Pick<Talk, "partnerId" | "viewerRole">): string | undefined {
  return talk.viewerRole === "invitee" ? undefined : talk.partnerId;
}

/** A talk's name as you see it: the one you were invited to is with its creator. */
export function talkTitle(
  talk: Pick<Talk, "title" | "goal" | "participants" | "viewerRole">
): string {
  if (talk.viewerRole === "invitee") {
    const name = otherPersonName(talk);
    if (name) return `Call with ${name}`;
  }
  return talk.title || talk.goal;
}

// =============================================================================
// Metrics & Summary
// =============================================================================

export type BalanceStatus = 'balanced' | 'mild_imbalance' | 'severe_imbalance';

export interface ParticipantBalance {
  id: string;
  name: string;
  percentage: number;
  /** Speaking time so far, in seconds, when the server sends it. */
  seconds?: number;
}

export interface TalkBalanceMetrics {
  participantA: ParticipantBalance;
  participantB: ParticipantBalance;
  status: BalanceStatus;
}

export interface KeyAgreement {
  title: string;
  description: string;
}

export interface TalkSummary {
  talkId: string;
  durationMinutes: number;
  consensusSummary: string;
  actionItems: string[];
  balance: TalkBalanceMetrics;
  interventionCount: number;
  keyAgreements: KeyAgreement[];
}

// =============================================================================
// Wizard / Form Types
// =============================================================================

export interface TalkWizardFormData {
  // Step 0: Identity & Bond
  partnerName: string;
  relationshipContext: string;

  // Step 1: Talk Goal
  goal: string;
  scheduledAt?: string;
  durationMinutes: number;

  // Step 2: Facilitator Calibration
  facilitator: FacilitatorConfig;

  // Step 4: Launch Hub
  platform: Platform;
  meetingUrl?: string;
}

export interface WizardStep {
  id: number;
  title: string;
  description: string;
  isComplete: boolean;
  isActive: boolean;
}

// =============================================================================
// Utility Types
// =============================================================================

export type TalkStatusGroup = 'active' | 'upcoming' | 'past';

export function getTalkStatusGroup(status: TalkStatus): TalkStatusGroup {
  switch (status) {
    case 'in_progress':
    case 'paused':
      return 'active';
    case 'draft':
    case 'pending_consent':
    case 'ready':
      return 'upcoming';
    case 'ended':
    case 'archived':
      return 'past';
  }
}

export function isTalkActive(status: TalkStatus): boolean {
  return status === 'in_progress' || status === 'paused';
}

export function canStartTalk(status: TalkStatus): boolean {
  return status === 'ready';
}

export function getStatusLabel(status: TalkStatus): string {
  const labels: Record<TalkStatus, string> = {
    draft: 'Draft',
    pending_consent: 'Awaiting Partner',
    ready: 'Ready to Start',
    in_progress: 'In Progress',
    paused: 'Paused',
    ended: 'Completed',
    archived: 'Archived',
  };
  return labels[status];
}
