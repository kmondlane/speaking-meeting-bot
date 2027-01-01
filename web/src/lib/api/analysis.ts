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
 * otherwise, and reads the chat again. `seen` is the `analysed_at` the page
 * showed: with a newer read there it is refused (409), since that one may rest
 * on a message you haven't seen. */
export function clearAtRisk(partnerId: string, seen: string | null): Promise<ChatAnalysis> {
  return apiRequest<ChatAnalysis>(`/partners/${encodeURIComponent(partnerId)}/analysis/clear`, {
    method: "POST",
    body: { seen },
  });
}

export function getPartnerJourney(partnerId: string): Promise<PartnerJourney> {
  return apiRequest<PartnerJourney>(`/partners/${encodeURIComponent(partnerId)}/journey`);
}
