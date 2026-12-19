/**
 * Talk preparation: shared files both people see, and private preparation
 * (a note and files) only its writer sees.
 */
import { ApiError, apiRequest, apiUrl } from "./client";
import type {
  PrepNote,
  TalkFileInfo,
  TalkFileListResponse,
  TalkFileVisibility,
} from "./types";

/** File types the talk accepts: text and chat exports, voice memos, PDFs, pictures. */
export const ACCEPTED_FILE_TYPES =
  ".txt,.md,.csv,.mp3,.m4a,.aac,.wav,.webm,.ogg,.opus,.pdf,.png,.jpg,.jpeg,.webp," +
  "text/plain,text/markdown,text/csv,audio/*,application/pdf,image/png,image/jpeg,image/webp";

/** Largest file the server accepts, in bytes. */
export const MAX_FILE_BYTES = 4 * 1024 * 1024;

function talkPath(talkId: string, rest: string): string {
  return `/talks/${encodeURIComponent(talkId)}${rest}`;
}

function tokenQuery(inviteToken?: string): string {
  return inviteToken ? `?invite_token=${encodeURIComponent(inviteToken)}` : "";
}

function readAsBase64(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      const result = String(reader.result || "");
      resolve(result.slice(result.indexOf(",") + 1));
    };
    reader.onerror = () => reject(reader.error ?? new Error("The file couldn't be read"));
    reader.readAsDataURL(file);
  });
}

export function listTalkFiles(talkId: string, inviteToken?: string): Promise<TalkFileListResponse> {
  return apiRequest<TalkFileListResponse>(talkPath(talkId, `/files${tokenQuery(inviteToken)}`));
}

export async function addTalkFile(
  talkId: string,
  file: File,
  visibility: TalkFileVisibility,
  inviteToken?: string
): Promise<TalkFileInfo> {
  if (file.size > MAX_FILE_BYTES) {
    throw new ApiError(`${file.name} is larger than 4 MB`, 413);
  }
  const data_base64 = await readAsBase64(file);
  return apiRequest<TalkFileInfo>(talkPath(talkId, "/files"), {
    method: "POST",
    body: {
      invite_token: inviteToken,
      name: file.name,
      content_type: file.type || "",
      visibility,
      data_base64,
    },
  });
}

export function removeTalkFile(talkId: string, fileId: string, inviteToken?: string): Promise<void> {
  return apiRequest<void>(
    talkPath(talkId, `/files/${encodeURIComponent(fileId)}${tokenQuery(inviteToken)}`),
    { method: "DELETE" }
  );
}

/** A file's content, typed for playing or opening in the browser. */
export async function fetchTalkFile(
  talkId: string,
  file: TalkFileInfo,
  inviteToken?: string
): Promise<Blob> {
  let response: Response;
  try {
    response = await fetch(
      apiUrl(talkPath(talkId, `/files/${encodeURIComponent(file.id)}/content${tokenQuery(inviteToken)}`)),
      { credentials: "include" }
    );
  } catch (err) {
    throw new ApiError("Can't reach the Diadi server. Check your connection and try again.", 0, err);
  }
  if (!response.ok) {
    throw new ApiError("That file couldn't be opened", response.status);
  }
  const data = await response.arrayBuffer();
  const type = file.kind === "text" ? "text/plain;charset=utf-8" : file.content_type;
  return new Blob([data], { type });
}

export function getPrepNote(talkId: string, inviteToken?: string): Promise<PrepNote> {
  return apiRequest<PrepNote>(talkPath(talkId, `/prep${tokenQuery(inviteToken)}`));
}

export function savePrepNote(talkId: string, text: string, inviteToken?: string): Promise<PrepNote> {
  return apiRequest<PrepNote>(talkPath(talkId, "/prep"), {
    method: "PUT",
    body: { invite_token: inviteToken, text },
  });
}
