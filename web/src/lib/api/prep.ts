/**
 * Talk preparation: shared files both people see, and private preparation
 * (a note and files) only its writer sees.
 */
import { apiRequest } from "./client";
import { fetchFile, fileBody } from "./files";
import type {
  PrepNote,
  TalkFileInfo,
  TalkFileListResponse,
  TalkFileVisibility,
} from "./types";

function talkPath(talkId: string, rest: string): string {
  return `/talks/${encodeURIComponent(talkId)}${rest}`;
}

function tokenQuery(inviteToken?: string): string {
  return inviteToken ? `?invite_token=${encodeURIComponent(inviteToken)}` : "";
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
  const body = await fileBody(file);
  return apiRequest<TalkFileInfo>(talkPath(talkId, "/files"), {
    method: "POST",
    body: { invite_token: inviteToken, visibility, ...body },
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
  return fetchFile(
    talkPath(talkId, `/files/${encodeURIComponent(file.id)}/content${tokenQuery(inviteToken)}`),
    file
  );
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
