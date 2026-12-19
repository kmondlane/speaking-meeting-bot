/** What to keep in mind about someone. Only you see any of it. */
import { apiRequest } from "./client";
import { fetchFile, fileBody } from "./files";
import type { PartnerFile, PartnerFiles, PartnerNote, PartnerNotes } from "./types";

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

export function listPartnerFiles(partnerId: string): Promise<PartnerFiles> {
  return apiRequest<PartnerFiles>(path(partnerId, "files"));
}

export async function addPartnerFile(partnerId: string, file: File): Promise<PartnerFile> {
  return apiRequest<PartnerFile>(path(partnerId, "files"), { method: "POST", body: await fileBody(file) });
}

export function fetchPartnerFile(partnerId: string, file: PartnerFile): Promise<Blob> {
  return fetchFile(path(partnerId, `files/${encodeURIComponent(file.id)}/content`), file);
}

export function removePartnerFile(partnerId: string, fileId: string): Promise<void> {
  return apiRequest<void>(path(partnerId, `files/${encodeURIComponent(fileId)}`), { method: "DELETE" });
}

/** Put away, for good, something Diadi took from your chat. */
export function hideKeepInMind(partnerId: string, pointId: string): Promise<void> {
  return apiRequest<void>(path(partnerId, `keep-in-mind/${encodeURIComponent(pointId)}/hide`), {
    method: "POST",
  });
}
