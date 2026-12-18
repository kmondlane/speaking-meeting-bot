/**
 * What Diadi makes of your chat with someone (only you see it), and the
 * pair's health journey, in words.
 */
import { apiRequest } from "./client";
import type { ChatAnalysis, ChatGlances, PartnerJourney } from "./types";

/** Each chat you keep, in a line, for the home screen. */
export function getChatGlances(): Promise<ChatGlances> {
  return apiRequest<ChatGlances>("/chats/glances");
}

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
