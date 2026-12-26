/** Who you have wished well for a holiday. Only you see it, and Diadi sends
 * nothing: you do, from your own WhatsApp. */
import { apiRequest } from "./client";
import type { MessageDrafts, OccasionMark, OccasionPage, OccasionSummary } from "./types";

/** The holidays whose pages are open now. */
export function listOccasions(): Promise<{ occasions: OccasionSummary[] }> {
  return apiRequest<{ occasions: OccasionSummary[] }>("/occasions");
}

export function getOccasion(id: string): Promise<OccasionPage> {
  return apiRequest<OccasionPage>(`/occasions/${encodeURIComponent(id)}`);
}

/** Say that you wished someone well some other way, that you haven't after
 * all, or that they aren't one to wish. */
export function markForOccasion(id: string, partnerId: string, mark: OccasionMark): Promise<void> {
  return apiRequest<void>(
    `/occasions/${encodeURIComponent(id)}/people/${encodeURIComponent(partnerId)}`,
    { method: "PUT", body: { mark } },
  );
}

/** A message to one person for the holiday, from your chat with them. `about`
 * is your own words for it, `notThis` a draft you want something else than, and
 * `anyway` that you asked for one, not only opened it. Asks the model once; nothing is kept. */
export function draftForOccasion(
  id: string,
  partnerId: string,
  ask: { greeting: string; about?: string; notThis?: string; anyway?: boolean },
): Promise<MessageDrafts> {
  return apiRequest<MessageDrafts>(
    `/occasions/${encodeURIComponent(id)}/people/${encodeURIComponent(partnerId)}/draft`,
    {
      method: "POST",
      body: {
        greeting: ask.greeting,
        about: ask.about ?? "",
        not_this: ask.notThis ?? "",
        anyway: ask.anyway ?? false,
      },
    },
  );
}
