/** What to keep in mind about someone. Only you see any of it. */
import { apiRequest } from "./client";
import type { NoteWords, PartnerNote, PartnerNotes } from "./types";

function path(partnerId: string, rest: string): string {
  return `/partners/${encodeURIComponent(partnerId)}/${rest}`;
}

export function listPartnerNotes(partnerId: string): Promise<PartnerNotes> {
  return apiRequest<PartnerNotes>(path(partnerId, "notes"));
}

export function addPartnerNote(partnerId: string, words: NoteWords): Promise<PartnerNote> {
  return apiRequest<PartnerNote>(path(partnerId, "notes"), { method: "POST", body: words });
}

export function changePartnerNote(partnerId: string, noteId: string, words: NoteWords): Promise<void> {
  return apiRequest<void>(path(partnerId, `notes/${encodeURIComponent(noteId)}`), {
    method: "PUT",
    body: words,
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

/** Bring back something put away by mistake. */
export function unhideKeepInMind(partnerId: string, pointId: string): Promise<void> {
  return apiRequest<void>(path(partnerId, `keep-in-mind/${encodeURIComponent(pointId)}/hide`), {
    method: "DELETE",
  });
}

/** "This doesn't look right" on the status or one of its reasons. */
export function statusNotRight(partnerId: string, itemId: string): Promise<void> {
  return apiRequest<void>(path(partnerId, `status/${encodeURIComponent(itemId)}/not-right`), {
    method: "POST",
  });
}

export function undoStatusNotRight(partnerId: string, itemId: string): Promise<void> {
  return apiRequest<void>(path(partnerId, `status/${encodeURIComponent(itemId)}/not-right`), {
    method: "DELETE",
  });
}
