/**
 * Getting ready for a talk: where it could get hard, ways to open, and a
 * tone check on a draft. Only the asker sees the answers; nothing is kept.
 */
import { apiRequest } from "./client";
import type {
  RehearsalGuidance,
  RehearsalMode,
  RehearsalReply,
  RehearsalStyle,
  RehearsalTurn,
  TalkFriction,
  TalkOpeners,
  ToneCheck,
} from "./types";

function coachPath(talkId: string, what: string): string {
  return `/talks/${encodeURIComponent(talkId)}/coach/${what}`;
}

export function getTalkFriction(talkId: string, inviteToken?: string): Promise<TalkFriction> {
  return apiRequest<TalkFriction>(coachPath(talkId, "friction"), {
    method: "POST",
    body: { invite_token: inviteToken },
  });
}

export function getOpeningLines(
  talkId: string,
  options: { inviteToken?: string; instruction?: string; previous?: string[] } = {},
): Promise<TalkOpeners> {
  return apiRequest<TalkOpeners>(coachPath(talkId, "openers"), {
    method: "POST",
    body: {
      invite_token: options.inviteToken,
      instruction: options.instruction ?? "",
      previous: options.previous ?? [],
    },
  });
}

export function checkTone(talkId: string, draft: string, inviteToken?: string): Promise<ToneCheck> {
  return apiRequest<ToneCheck>(coachPath(talkId, "tone"), {
    method: "POST",
    body: { invite_token: inviteToken, draft },
  });
}

/** Diadi, playing the other person, says its next line. */
export function rehearse(
  talkId: string,
  options: {
    inviteToken?: string;
    style: RehearsalStyle;
    mode: RehearsalMode;
    guidance: RehearsalGuidance;
    turns: RehearsalTurn[];
  },
): Promise<RehearsalReply> {
  return apiRequest<RehearsalReply>(`/talks/${encodeURIComponent(talkId)}/rehearse`, {
    method: "POST",
    body: {
      invite_token: options.inviteToken,
      style: options.style,
      mode: options.mode,
      guidance: options.guidance,
      turns: options.turns,
    },
  });
}
