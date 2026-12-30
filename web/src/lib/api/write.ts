/**
 * Writing to someone between talks, with Diadi's help. Only you see any of
 * it, and Diadi never sends anything: you send from your own WhatsApp.
 */
import { apiRequest } from "./client";
import type {
  DismissWhy,
  DraftChange,
  DraftChanges,
  MessageDrafts,
  SuggestionKind,
  ToneCheck,
  WriteContext,
  WriteIdeas,
} from "./types";

function partnerPath(partnerId: string, rest: string): string {
  return `/partners/${encodeURIComponent(partnerId)}/${rest}`;
}

/** Put what you want to say into a message you could send. `replyTo` is the
 * message of theirs you are answering. Nothing is kept. */
export function draftMessage(
  partnerId: string,
  about: string,
  replyTo?: string | null,
): Promise<MessageDrafts> {
  return apiRequest<MessageDrafts>(partnerPath(partnerId, "write/draft"), {
    method: "POST",
    body: { about, reply_to: replyTo ?? null },
  });
}

/** How a message you wrote might land. Nothing is kept. */
export function checkMessage(partnerId: string, text: string): Promise<ToneCheck> {
  return apiRequest<ToneCheck>(partnerPath(partnerId, "write/check"), {
    method: "POST",
    body: { text },
  });
}

/** What you did with a suggested message. */
export function markSuggestion(
  partnerId: string,
  suggestionId: string,
  mark: { action: "copied" | "opened" | "dismissed"; why?: DismissWhy; kind?: SuggestionKind },
): Promise<void> {
  return apiRequest<void>(
    partnerPath(partnerId, `suggestions/${encodeURIComponent(suggestionId)}/mark`),
    { method: "POST", body: mark },
  );
}

/** Stop, or start again, suggesting messages for this person. */
export function muteSuggestions(partnerId: string, muted: boolean): Promise<{ muted: boolean }> {
  return apiRequest<{ muted: boolean }>(partnerPath(partnerId, "suggestions/muted"), {
    method: "PUT",
    body: { muted },
  });
}

/** The last messages, what is coming up and your open goals with someone,
 * for writing to them. Never asks the model. */
export function getWriteContext(partnerId: string): Promise<WriteContext> {
  return apiRequest<WriteContext>(partnerPath(partnerId, "write/context"));
}

/** A few things you could say, each from messages it cites. Made again only
 * when the chat changes. */
export function getWriteIdeas(partnerId: string): Promise<WriteIdeas> {
  return apiRequest<WriteIdeas>(partnerPath(partnerId, "write/ideas"), { method: "POST" });
}

/** Keep a message Diadi wrote beside what you made of it. The server keeps it
 * only for someone chosen to try another model with. */
export function keepChange(
  partnerId: string,
  change: DraftChange & { read_by: string | null },
): Promise<void> {
  return apiRequest<void>(partnerPath(partnerId, "write/changes"), {
    method: "POST",
    body: change,
  });
}

export function getChanges(partnerId: string): Promise<DraftChanges> {
  return apiRequest<DraftChanges>(partnerPath(partnerId, "write/changes"));
}

export function deleteChanges(partnerId: string): Promise<void> {
  return apiRequest<void>(partnerPath(partnerId, "write/changes"), { method: "DELETE" });
}
