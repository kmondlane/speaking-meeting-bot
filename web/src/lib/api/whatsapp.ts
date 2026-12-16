/**
 * WhatsApp sync between talks: each person opts in with their own number,
 * and once both have, Diadi makes a WhatsApp chat for the two of them.
 */
import { apiRequest, apiUrl } from "./client";
import type {
  WhatsAppChatList,
  WhatsAppDeploymentStatus,
  WhatsAppImportStatus,
  WhatsAppLink,
  WhatsAppStatus,
} from "./types";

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

/** Whether a phone is linked; to this Diadi's owner, also which one. */
export function getWhatsAppLink(): Promise<WhatsAppLink> {
  return apiRequest<WhatsAppLink>("/whatsapp/link");
}

/** Start linking: the gateway gets ready to show a code to scan. */
export function startWhatsAppLink(): Promise<WhatsAppLink> {
  return apiRequest<WhatsAppLink>("/whatsapp/link/start", { method: "POST" });
}

/** The code to scan with WhatsApp on the phone, as a picture. */
export async function fetchWhatsAppQr(): Promise<Blob> {
  const response = await fetch(apiUrl("/whatsapp/link/qr"), {
    credentials: "include",
    cache: "no-store",
  });
  if (!response.ok) throw new Error(`No code to scan (${response.status})`);
  return response.blob();
}

/** Your most recent one-to-one chats, to pick who to bring in. */
export function listWhatsAppChats(): Promise<WhatsAppChatList> {
  return apiRequest<WhatsAppChatList>("/whatsapp/chats");
}

/** Bring in the people you picked; each becomes a partner. */
export function importWhatsAppChats(chatIds: string[]): Promise<WhatsAppImportStatus> {
  return apiRequest<WhatsAppImportStatus>("/whatsapp/import", {
    method: "POST",
    body: { chat_ids: chatIds },
  });
}

/** How bringing your people in is going, one line per person. */
export function getWhatsAppImport(): Promise<WhatsAppImportStatus> {
  return apiRequest<WhatsAppImportStatus>("/whatsapp/import");
}

