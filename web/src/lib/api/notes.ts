/** What to keep in mind about someone. Only you see any of it. */
import { apiRequest } from "./client";
import type { PartnerNote, PartnerNotes } from "./types";

function path(partnerId: string, rest: string): string {
  return `/partners/${encodeURIComponent(partnerId)}/${rest}`;
}

export function listPartnerNotes(partnerId: string): Promise<PartnerNotes> {
  return apiRequest<PartnerNotes>(path(partnerId, "notes"));
}

export function addPartnerNote(partnerId: string, text: string): Promise<PartnerNote> {
  return apiRequest<PartnerNote>(path(partnerId, "notes"), { method: "POST", body: { text } });
}

export function changePartnerNote(partnerId: string, noteId: string, text: string): Promise<void> {
  return apiRequest<void>(path(partnerId, `notes/${encodeURIComponent(noteId)}`), {
    method: "PUT",
    body: { text },
  });
}

export function removePartnerNote(partnerId: string, noteId: string): Promise<void> {
  return apiRequest<void>(path(partnerId, `notes/${encodeURIComponent(noteId)}`), {
    method: "DELETE",
  });
}

/** Put away, for good, something Diadi took from your chat. */
export function hideKeepInMind(partnerId: string, pointId: string): Promise<void> {
  return apiRequest<void>(path(partnerId, `keep-in-mind/${encodeURIComponent(pointId)}/hide`), {
    method: "POST",
  });
}
