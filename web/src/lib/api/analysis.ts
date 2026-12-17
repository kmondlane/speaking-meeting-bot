/**
 * What Diadi makes of your chat with someone (only you see it), and the
 * pair's health journey, in words.
 */
import { apiRequest } from "./client";
import type { ChatAnalysis, PartnerJourney } from "./types";

export function getPartnerAnalysis(partnerId: string): Promise<ChatAnalysis> {
  return apiRequest<ChatAnalysis>(`/partners/${encodeURIComponent(partnerId)}/analysis`);
}

/** Read the chat again now. */
export function readPartnerChatAgain(partnerId: string): Promise<ChatAnalysis> {
  return apiRequest<ChatAnalysis>(`/partners/${encodeURIComponent(partnerId)}/analysis/read`, {
    method: "POST",
  });
}

export function getPartnerJourney(partnerId: string): Promise<PartnerJourney> {
  return apiRequest<PartnerJourney>(`/partners/${encodeURIComponent(partnerId)}/journey`);
}
