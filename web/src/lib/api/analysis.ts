/**
 * What Diadi makes of your chat with someone (only you see it), and the
 * pair's health journey, in words.
 */
import { apiRequest } from "./client";
import type { ChatAnalysis, ChatGlances, PartnerJourney, PeopleChanges } from "./types";

/** Each chat you keep, in a line, for the home screen. */
export function getChatGlances(): Promise<ChatGlances> {
  return apiRequest<ChatGlances>("/chats/glances");
}

/**
 * Whether anything behind your people's statuses changed: a message kept by
 * live sync, a read finishing. Cheap: the server opens no message for it.
 */
export function getPeopleChanges(): Promise<PeopleChanges> {
  return apiRequest<PeopleChanges>("/people/changes");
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

/** Nobody is at risk in this chat: takes that away until a newer message says
 * otherwise, and reads the chat again. */
export function clearAtRisk(partnerId: string): Promise<ChatAnalysis> {
  return apiRequest<ChatAnalysis>(`/partners/${encodeURIComponent(partnerId)}/analysis/clear`, {
    method: "POST",
  });
}

export function getPartnerJourney(partnerId: string): Promise<PartnerJourney> {
  return apiRequest<PartnerJourney>(`/partners/${encodeURIComponent(partnerId)}/journey`);
}
