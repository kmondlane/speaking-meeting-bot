/**
 * WhatsApp sync between talks: each person opts in with their own number,
 * and once both have, Diadi makes a WhatsApp chat for the two of them.
 */
import { apiRequest } from "./client";
import type { WhatsAppDeploymentStatus, WhatsAppStatus } from "./types";

export function getWhatsApp(talkId: string, inviteToken?: string): Promise<WhatsAppStatus> {
  return apiRequest<WhatsAppStatus>(`/talks/${encodeURIComponent(talkId)}/whatsapp`, {
    query: { invite_token: inviteToken },
  });
}

export function joinWhatsApp(
  talkId: string,
  data: { phone: string; consent: boolean; invite_token?: string },
): Promise<WhatsAppStatus> {
  return apiRequest<WhatsAppStatus>(`/talks/${encodeURIComponent(talkId)}/whatsapp`, {
    method: "POST",
    body: data,
  });
}

export function leaveWhatsApp(talkId: string, inviteToken?: string): Promise<WhatsAppStatus> {
  return apiRequest<WhatsAppStatus>(`/talks/${encodeURIComponent(talkId)}/whatsapp/leave`, {
    method: "POST",
    body: { invite_token: inviteToken },
  });
}

/** Whether this Diadi's own WhatsApp number is linked. */
export function getWhatsAppDeploymentStatus(): Promise<WhatsAppDeploymentStatus> {
  return apiRequest<WhatsAppDeploymentStatus>("/whatsapp/status");
}
