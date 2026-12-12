/**
 * Partners and post-talk check-ins: the pair's relationship health.
 */
import { apiRequest } from "./client";
import type {
  CheckInRequest,
  CheckInResponse,
  PartnerDetail,
  PartnerListResponse,
  RelationshipHealth,
} from "./types";

export function recordCheckIn(talkId: string, data: CheckInRequest): Promise<CheckInResponse> {
  return apiRequest<CheckInResponse>(`/talks/${encodeURIComponent(talkId)}/check-in`, {
    method: "POST",
    body: data,
  });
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
