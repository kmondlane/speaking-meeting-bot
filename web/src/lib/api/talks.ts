/**
 * The Diadi /talks API. No MeetingBaas key is sent: the server uses its own.
 */
import { apiRequest } from "./client";
import type {
  ConsentRequest,
  ConsentResponse,
  CreateTalkRequest,
  CreateTalkResponse,
  DeleteTalkResponse,
  EndTalkResponse,
  ListTalksParams,
  PauseResumeResponse,
  RecordingChoice,
  RecordingDeletions,
  StepInChoice,
  StartTalkRequest,
  StartTalkResponse,
  Talk,
  TalkListResponse,
  TalkSummary,
  TalkTranscript,
} from "./types";

const talkPath = (talkId: string, suffix = "") => `/talks/${encodeURIComponent(talkId)}${suffix}`;

export function createTalk(request: CreateTalkRequest): Promise<CreateTalkResponse> {
  return apiRequest<CreateTalkResponse>("/talks", { method: "POST", body: request });
}

export function listTalks(params: ListTalksParams = {}): Promise<TalkListResponse> {
  return apiRequest<TalkListResponse>("/talks", {
    query: { status_filter: params.status, limit: params.limit, offset: params.offset },
  });
}

export function getTalk(talkId: string): Promise<Talk> {
  return apiRequest<Talk>(talkPath(talkId));
}

export function getTalkByInviteToken(inviteToken: string): Promise<Talk> {
  return apiRequest<Talk>(`/talks/invite/${encodeURIComponent(inviteToken)}`);
}

export function recordConsent(talkId: string, data: ConsentRequest): Promise<ConsentResponse> {
  return apiRequest<ConsentResponse>(talkPath(talkId, "/consent"), { method: "POST", body: data });
}

/** You agree the call is recorded and transcribed. The partner passes their invite token. */
export function agreeToRecording(
  talkId: string,
  inviteToken?: string,
  agreedTo?: string,
  remember?: boolean,
): Promise<void> {
  return apiRequest<void>(talkPath(talkId, "/recording-agreement"), {
    method: "POST",
    body: { agreed: true, invite_token: inviteToken, agreed_to: agreedTo, remember },
  });
}

/** The creator changes what a call keeps, before it starts. */
export function changeRecording(talkId: string, choice: RecordingChoice): Promise<Talk> {
  return apiRequest<Talk>(talkPath(talkId, "/recording"), { method: "PUT", body: choice });
}

/** Your own answer to when Diadi may step in, before the call starts. The
 * partner passes their invite token. */
export function changeStepIn(
  talkId: string,
  choices: StepInChoice[],
  inviteToken?: string,
): Promise<Talk> {
  return apiRequest<Talk>(talkPath(talkId, "/step-in"), {
    method: "PUT",
    body: { choices, invite_token: inviteToken },
  });
}

/** Whether this Diadi offers a choice of what a call keeps. */
export function getRecordingOptions(): Promise<{ offered: boolean }> {
  return apiRequest<{ offered: boolean }>("/me/recording-options");
}

export function getTranscript(talkId: string, inviteToken?: string): Promise<TalkTranscript> {
  return apiRequest<TalkTranscript>(talkPath(talkId, "/transcript"), {
    query: { invite_token: inviteToken },
  });
}

export function startTalk(
  talkId: string,
  request: StartTalkRequest = {},
): Promise<StartTalkResponse> {
  return apiRequest<StartTalkResponse>(talkPath(talkId, "/start"), { method: "POST", body: request });
}

/** The invited partner passes their invite token; the creator passes none. */
/** `onBreak`: a card's "take a break" button, which Diadi answers aloud. */
export function pauseTalk(
  talkId: string,
  inviteToken?: string,
  onBreak?: boolean,
): Promise<PauseResumeResponse> {
  return apiRequest<PauseResumeResponse>(talkPath(talkId, "/pause"), {
    method: "POST",
    query: { invite_token: inviteToken, on_break: onBreak ? "true" : undefined },
  });
}

export function resumeTalk(talkId: string, inviteToken?: string): Promise<PauseResumeResponse> {
  return apiRequest<PauseResumeResponse>(talkPath(talkId, "/resume"), {
    method: "POST",
    query: { invite_token: inviteToken },
  });
}

export function endTalk(talkId: string, inviteToken?: string): Promise<EndTalkResponse> {
  return apiRequest<EndTalkResponse>(talkPath(talkId, "/end"), {
    method: "POST",
    query: { invite_token: inviteToken },
  });
}

export function getTalkSummary(talkId: string, inviteToken?: string): Promise<TalkSummary> {
  return apiRequest<TalkSummary>(talkPath(talkId, "/summary"), {
    query: { invite_token: inviteToken },
  });
}

/**
 * The creator deletes a talk, everything Diadi kept from it, and its recording
 * at MeetingBaas. No body when the call never started: nothing was recorded.
 */
export function deleteTalk(talkId: string): Promise<DeleteTalkResponse | undefined> {
  return apiRequest<DeleteTalkResponse | undefined>(`/talks/${encodeURIComponent(talkId)}`, {
    method: "DELETE",
  });
}

export function getRecordingDeletions(): Promise<RecordingDeletions> {
  return apiRequest<RecordingDeletions>("/me/recording-deletions");
}
