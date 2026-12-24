import type { Talk as ApiTalk } from "@/lib/api/types";
import type { Talk, TalkStatus } from "@/types/talk";

/**
 * Transform API talk (snake_case) to frontend talk (camelCase)
 */
export function transformTalk(apiTalk: ApiTalk): Talk {
  return {
    id: apiTalk.id,
    title: apiTalk.title,
    goal: apiTalk.goal,
    relationshipContext: apiTalk.relationship_context,
    partnerId: apiTalk.partner_id ?? undefined,
    platform: apiTalk.platform as Talk["platform"],
    meetingUrl: apiTalk.meeting_url,
    durationMinutes: apiTalk.duration_minutes,
    scheduledAt: apiTalk.scheduled_at,
    status: apiTalk.status as TalkStatus,
    participants: apiTalk.participants.map((p) => ({
      id: p.id,
      name: p.name,
      role: p.role as "creator" | "invitee",
      consented: p.consented,
      recordingAgreed: !!p.recording_agreed_at,
    })),
    facilitator: {
      persona: apiTalk.facilitator.persona as Talk["facilitator"]["persona"],
      activity: apiTalk.facilitator.activity ?? "lead",
      voice: apiTalk.facilitator.voice ?? undefined,
      interruptAuthority: apiTalk.facilitator.interrupt_authority,
      anonymousMode: apiTalk.facilitator.anonymous_mode ?? false,
      sentimentAnalysis: apiTalk.facilitator.sentiment_analysis ?? true,
      tensionAlerts: apiTalk.facilitator.tension_alerts ?? true,
      dialogueEquity: apiTalk.facilitator.dialogue_equity ?? true,
      directInquiry: apiTalk.facilitator.direct_inquiry,
      silenceDetection: apiTalk.facilitator.silence_detection,
    },
    createdAt: apiTalk.created_at,
    inviteToken: apiTalk.invite_token,
    botId: apiTalk.bot_id,
    clientId: apiTalk.client_id,
    viewerRole: apiTalk.viewer_role ?? undefined,
  };
}
