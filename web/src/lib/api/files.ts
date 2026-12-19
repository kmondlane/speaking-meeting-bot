/** What every file upload shares: a call's files and the ones you keep about someone. */
import { ApiError, apiUrl } from "./client";
import type { TalkFileKind } from "./types";

/** File types the server accepts: text and chat exports, voice memos, PDFs, pictures. */
export const ACCEPTED_FILE_TYPES =
  ".txt,.md,.csv,.mp3,.m4a,.aac,.wav,.webm,.ogg,.opus,.pdf,.png,.jpg,.jpeg,.webp," +
  "text/plain,text/markdown,text/csv,audio/*,application/pdf,image/png,image/jpeg,image/webp";

/** Largest file the server accepts, in bytes. */
export const MAX_FILE_BYTES = 4 * 1024 * 1024;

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

/** A file as the server takes it; throws when it is too large to send. */
export async function fileBody(
  file: File
): Promise<{ name: string; content_type: string; data_base64: string }> {
  if (file.size > MAX_FILE_BYTES) {
    throw new ApiError(`${file.name} is larger than 4 MB`, 413);
  }
  return { name: file.name, content_type: file.type || "", data_base64: await readAsBase64(file) };
}

/** A file's content, typed for playing or opening in the browser. */
export async function fetchFile(
  path: string,
  file: { kind: TalkFileKind; content_type: string }
): Promise<Blob> {
  let response: Response;
  try {
    response = await fetch(apiUrl(path), { credentials: "include" });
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
