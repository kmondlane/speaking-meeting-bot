/**
 * The Diadi /talks API.
 *
 * Functions keep an optional trailing `apiKey` argument because pages still
 * pass one; it is ignored, since the server uses its own MeetingBaas key.
 */
import { apiRequest } from "./client";
import type {
  ConsentRequest,
  ConsentResponse,
  CreateTalkRequest,
  CreateTalkResponse,
  EndTalkResponse,
  ListTalksParams,
  PauseResumeResponse,
  StartTalkRequest,
  StartTalkResponse,
  Talk,
  TalkListResponse,
  TalkSummary,
} from "./types";

const talkPath = (talkId: string, suffix = "") => `/talks/${encodeURIComponent(talkId)}${suffix}`;

export function createTalk(request: CreateTalkRequest, _apiKey?: string): Promise<CreateTalkResponse> {
  return apiRequest<CreateTalkResponse>("/talks", { method: "POST", body: request });
}

export function listTalks(params: ListTalksParams = {}, _apiKey?: string): Promise<TalkListResponse> {
  return apiRequest<TalkListResponse>("/talks", {
    query: { status_filter: params.status, limit: params.limit, offset: params.offset },
  });
}

export function getTalk(talkId: string, _apiKey?: string): Promise<Talk> {
  return apiRequest<Talk>(talkPath(talkId));
}

export function getTalkByInviteToken(inviteToken: string): Promise<Talk> {
  return apiRequest<Talk>(`/talks/invite/${encodeURIComponent(inviteToken)}`);
}

export function recordConsent(talkId: string, data: ConsentRequest): Promise<ConsentResponse> {
  return apiRequest<ConsentResponse>(talkPath(talkId, "/consent"), { method: "POST", body: data });
}

export function startTalk(
  talkId: string,
  request: StartTalkRequest = {},
  _apiKey?: string
): Promise<StartTalkResponse> {
  return apiRequest<StartTalkResponse>(talkPath(talkId, "/start"), { method: "POST", body: request });
}

export function pauseTalk(talkId: string, _apiKey?: string): Promise<PauseResumeResponse> {
  return apiRequest<PauseResumeResponse>(talkPath(talkId, "/pause"), { method: "POST" });
}

export function resumeTalk(talkId: string, _apiKey?: string): Promise<PauseResumeResponse> {
  return apiRequest<PauseResumeResponse>(talkPath(talkId, "/resume"), { method: "POST" });
}

export function endTalk(talkId: string, _apiKey?: string): Promise<EndTalkResponse> {
  return apiRequest<EndTalkResponse>(talkPath(talkId, "/end"), { method: "POST" });
}

export function getTalkSummary(talkId: string, _apiKey?: string): Promise<TalkSummary> {
  return apiRequest<TalkSummary>(talkPath(talkId, "/summary"));
}
