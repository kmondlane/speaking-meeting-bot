/**
 * Partners and post-talk check-ins: the pair's relationship health.
 */
import { apiRequest, apiUrl } from "./client";
import type {
  ArtifactsByPerson,
  PartnerArtifacts,
  CheckInRequest,
  CheckInResponse,
  FollowUp,
  FollowUpListResponse,
  FollowUpPostRequest,
  NotifyRequest,
  NotifyResponse,
  PartnerCreateRequest,
  PartnerDescribeRequest,
  PartnerRenameRequest,
  PartnerDetail,
  PartnerSummary,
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

/** Add someone yourself, before any talk. */
export function addPartner(data: PartnerCreateRequest): Promise<PartnerSummary> {
  return apiRequest<PartnerSummary>("/partners", { method: "POST", body: data });
}

/** Say how you'd describe the bond; replaces a guess Diadi filled in. */
export function describePartner(
  partnerId: string,
  data: PartnerDescribeRequest,
): Promise<PartnerDetail> {
  return apiRequest<PartnerDetail>(`/partners/${encodeURIComponent(partnerId)}/relationship`, {
    method: "PUT",
    body: data,
  });
}

/** Change what you call someone you added. Only you see it. */
export function renamePartner(partnerId: string, data: PartnerRenameRequest): Promise<PartnerDetail> {
  return apiRequest<PartnerDetail>(`/partners/${encodeURIComponent(partnerId)}/name`, {
    method: "PUT",
    body: data,
  });
}

/** Remove someone you added (only while you have no talks with them). */
export function removePartner(partnerId: string): Promise<void> {
  return apiRequest<void>(`/partners/${encodeURIComponent(partnerId)}`, { method: "DELETE" });
}

function readAsBase64(file: Blob): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result).split(",", 2)[1] ?? "");
    reader.onerror = () => reject(reader.error ?? new Error("Couldn't read the picture"));
    reader.readAsDataURL(file);
  });
}

/** A picture for someone you added: PNG, JPEG or WebP, up to 2 MB. */
export async function setPartnerPhoto(partnerId: string, file: Blob): Promise<void> {
  const data_base64 = await readAsBase64(file);
  await apiRequest<void>(`/partners/${encodeURIComponent(partnerId)}/photo`, {
    method: "POST",
    body: { data_base64 },
  });
}

/** Their picture, fetched with your session (only you can see it). */
export async function fetchPartnerPhoto(partnerId: string): Promise<Blob> {
  const response = await fetch(apiUrl(`/partners/${encodeURIComponent(partnerId)}/photo`), {
    credentials: "include",
  });
  if (!response.ok) throw new Error(`No picture (${response.status})`);
  return response.blob();
}

/** The status from calls you both let Diadi remember, for the invited partner. */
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

/** Write down something the two of you agreed, once the call has ended. */
export function addFollowUp(talkId: string, title: string, inviteToken?: string): Promise<FollowUp> {
  return apiRequest<FollowUp>(`/talks/${encodeURIComponent(talkId)}/follow-ups`, {
    method: "POST",
    body: { title, invite_token: inviteToken },
  });
}

export function postFollowUp(talkId: string, followUpId: string, data: FollowUpPostRequest): Promise<FollowUp> {
  return apiRequest<FollowUp>(
    `/talks/${encodeURIComponent(talkId)}/follow-ups/${encodeURIComponent(followUpId)}`,
    { method: "POST", body: data },
  );
}

/** Take out an agreement or action item the summary got wrong, for both. */
export function removeSummaryItem(talkId: string, followUpId: string, inviteToken?: string): Promise<void> {
  const query = inviteToken ? `?invite_token=${encodeURIComponent(inviteToken)}` : "";
  return apiRequest<void>(
    `/talks/${encodeURIComponent(talkId)}/follow-ups/${encodeURIComponent(followUpId)}${query}`,
    { method: "DELETE" },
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

/** The files from your talks with this person that you can see. */
export function getPartnerArtifacts(partnerId: string): Promise<PartnerArtifacts> {
  return apiRequest<PartnerArtifacts>(`/partners/${encodeURIComponent(partnerId)}/artifacts`);
}

/** Every file you can see, by the person the talk was with. */
export function getAllArtifacts(): Promise<ArtifactsByPerson> {
  return apiRequest<ArtifactsByPerson>("/artifacts");
}

