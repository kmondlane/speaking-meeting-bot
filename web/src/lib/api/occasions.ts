/** Who you have wished well for a holiday. Only you see it, and Diadi sends
 * nothing: you do, from your own WhatsApp. */
import { apiRequest } from "./client";
import type { OccasionDrafts, OccasionMark, OccasionPage, OccasionSummary } from "./types";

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

/** Messages to one person for the holiday, to choose from, from your chat with them. `about`
 * is your own words for it, `notThis` those you want others than, and `anyway`
 * that you asked for them after they were held back. Asks the model once;
 * nothing is kept. */
export function draftForOccasion(
  id: string,
  partnerId: string,
  ask: { greeting: string; about?: string; notThis?: string; anyway?: boolean },
): Promise<OccasionDrafts> {
  return apiRequest<OccasionDrafts>(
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
