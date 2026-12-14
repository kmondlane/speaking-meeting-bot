/**
 * Partners and post-talk check-ins: the pair's relationship health.
 */
import { apiRequest } from "./client";
import type {
  CheckInRequest,
  CheckInResponse,
  FollowUp,
  FollowUpListResponse,
  FollowUpPostRequest,
  NotifyRequest,
  NotifyResponse,
  PartnerDetail,
  PartnerListResponse,
  PartnerRememberResponse,
  RelationshipHealth,
  RememberRequest,
  RememberResponse,
  TalkRequest,
  TalkRequestAnswer,
  TalkRequestCreate,
  TalkRequestListResponse,
} from "./types";

export function recordCheckIn(talkId: string, data: CheckInRequest): Promise<CheckInResponse> {
  return apiRequest<CheckInResponse>(`/talks/${encodeURIComponent(talkId)}/check-in`, {
    method: "POST",
    body: data,
  });
}

/** Whether you have checked in on a talk (never anyone's answers). */
export function getCheckIn(talkId: string, inviteToken?: string): Promise<CheckInResponse> {
  const query = inviteToken ? `?invite_token=${encodeURIComponent(inviteToken)}` : "";
  return apiRequest<CheckInResponse>(`/talks/${encodeURIComponent(talkId)}/check-in${query}`);
}

export function listPartners(): Promise<PartnerListResponse> {
  return apiRequest<PartnerListResponse>("/partners");
}

export function getPartner(partnerId: string): Promise<PartnerDetail> {
  return apiRequest<PartnerDetail>(`/partners/${encodeURIComponent(partnerId)}`);
}

/** The same status the creator sees, for the invited partner (symmetric visibility). */
export function getHealthByInviteToken(inviteToken: string): Promise<RelationshipHealth> {
  return apiRequest<RelationshipHealth>(`/talks/invite/${encodeURIComponent(inviteToken)}/health`);
}

/** One person turns "Remember our talks" on or off for one talk. */
export function setTalkMemory(talkId: string, data: RememberRequest): Promise<RememberResponse> {
  return apiRequest<RememberResponse>(`/talks/${encodeURIComponent(talkId)}/remember`, {
    method: "POST",
    body: data,
  });
}

/** The creator turns "Remember our talks" on or off for every talk with a partner. */
export function setPartnerMemory(partnerId: string, remember: boolean): Promise<PartnerRememberResponse> {
  return apiRequest<PartnerRememberResponse>(`/partners/${encodeURIComponent(partnerId)}/remember`, {
    method: "POST",
    body: { remember },
  });
}

export function listFollowUps(talkId: string, inviteToken?: string): Promise<FollowUpListResponse> {
  const query = inviteToken ? `?invite_token=${encodeURIComponent(inviteToken)}` : "";
  return apiRequest<FollowUpListResponse>(`/talks/${encodeURIComponent(talkId)}/follow-ups${query}`);
}

export function postFollowUp(talkId: string, followUpId: string, data: FollowUpPostRequest): Promise<FollowUp> {
  return apiRequest<FollowUp>(
    `/talks/${encodeURIComponent(talkId)}/follow-ups/${encodeURIComponent(followUpId)}`,
    { method: "POST", body: data },
  );
}

/** The reader has seen the follow-ups, so nothing in them is new for them. */
export function markFollowUpsSeen(talkId: string, inviteToken?: string): Promise<FollowUpListResponse> {
  return apiRequest<FollowUpListResponse>(`/talks/${encodeURIComponent(talkId)}/follow-ups/seen`, {
    method: "POST",
    body: { invite_token: inviteToken },
  });
}

/** Get, or stop getting, an email when the other person adds a note. */
export function setNoteEmails(talkId: string, data: NotifyRequest): Promise<NotifyResponse> {
  return apiRequest<NotifyResponse>(`/talks/${encodeURIComponent(talkId)}/notify`, {
    method: "POST",
    body: data,
  });
}

/** Requests for the next talk made from this one, newest first. */
export function listTalkRequests(talkId: string, inviteToken?: string): Promise<TalkRequestListResponse> {
  const query = inviteToken ? `?invite_token=${encodeURIComponent(inviteToken)}` : "";
  return apiRequest<TalkRequestListResponse>(`/talks/${encodeURIComponent(talkId)}/talk-requests${query}`);
}

/** Ask the other person for a talk: a goal, up to three times and a short note. */
export function askForTalk(talkId: string, data: TalkRequestCreate): Promise<TalkRequest> {
  return apiRequest<TalkRequest>(`/talks/${encodeURIComponent(talkId)}/talk-requests`, {
    method: "POST",
    body: data,
  });
}

/** Accept (with one of the suggested times) or decline; the sender can withdraw. */
export function answerTalkRequest(
  talkId: string,
  requestId: string,
  data: TalkRequestAnswer,
): Promise<TalkRequest> {
  return apiRequest<TalkRequest>(
    `/talks/${encodeURIComponent(talkId)}/talk-requests/${encodeURIComponent(requestId)}`,
    { method: "POST", body: data },
  );
}
