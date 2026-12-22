/**
 * WhatsApp sync between talks: each person opts in with their own number,
 * and once both have, Diadi makes a WhatsApp chat for the two of them.
 */
import { apiRequest, apiUrl } from "./client";
import type {
  ManageSync,
  WordsSaved,
  ChatExportResult,
  ChatHistory,
  ChatShared,
  WhatsAppChatList,
  WhatsAppContactList,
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

/** People saved on the linked phone, to find someone who isn't in a recent chat. */
export function listWhatsAppContacts(): Promise<WhatsAppContactList> {
  return apiRequest<WhatsAppContactList>("/whatsapp/contacts");
}

/** The WhatsApp picture of someone you picked, or null when there's none to show. */
export async function fetchWhatsAppPicture(chatId: string): Promise<Blob | null> {
  const response = await fetch(apiUrl("/whatsapp/picture"), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ chat_id: chatId }),
    credentials: "include",
    cache: "no-store",
  });
  return response.status === 200 ? response.blob() : null;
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

/** How much of your chat with this person Diadi keeps, and from when. */
export function getChatHistory(partnerId: string): Promise<ChatHistory> {
  return apiRequest<ChatHistory>(`/partners/${encodeURIComponent(partnerId)}/history`);
}

/** How many photos, voice notes, reactions and so on each of you sent. */
export function getChatShared(partnerId: string): Promise<ChatShared> {
  const tz = Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
  return apiRequest<ChatShared>(
    `/partners/${encodeURIComponent(partnerId)}/history/shared?tz=${encodeURIComponent(tz)}`,
  );
}

/** Read this person's chat from the linked phone again. */
export function syncChatHistory(partnerId: string): Promise<ChatHistory> {
  return apiRequest<ChatHistory>(`/partners/${encodeURIComponent(partnerId)}/history/sync`, {
    method: "POST",
  });
}

/**
 * Add a WhatsApp chat export. When Diadi can't tell which sender is you, it
 * answers 409 with `senders`; send again with `me`.
 */
export function addChatExport(
  partnerId: string,
  file: { name: string; dataBase64: string; me?: string },
): Promise<ChatExportResult> {
  return apiRequest<ChatExportResult>(
    `/partners/${encodeURIComponent(partnerId)}/history/export`,
    {
      method: "POST",
      body: {
        name: file.name,
        data_base64: file.dataBase64,
        me: file.me ?? null,
        // The export has no time zone: send this browser's, so each message is
        // read with its own date's offset (a chat can run across a clock change).
        time_zone: Intl.DateTimeFormat().resolvedOptions().timeZone || null,
        // Today's offset from UTC, for a zone the server doesn't know: London in summer is 60.
        utc_offset_minutes: -new Date().getTimezoneOffset(),
      },
    },
  );
}

/** The people whose chats Diadi keeps for you, and your words left out. */
export function getManageSync(): Promise<ManageSync> {
  return apiRequest<ManageSync>("/whatsapp/manage");
}

/** Replace the words left out; kept messages with them are deleted. */
export function saveWordsLeftOut(words: string[]): Promise<WordsSaved> {
  return apiRequest<WordsSaved>("/whatsapp/manage/words", { method: "PUT", body: { words } });
}

/** Delete what's kept of your chat with this person; they stay. */
export function forgetChatHistory(partnerId: string): Promise<void> {
  return apiRequest<void>(`/partners/${encodeURIComponent(partnerId)}/history`, {
    method: "DELETE",
  });
}

