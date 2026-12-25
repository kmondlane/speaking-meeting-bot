/** Who you have wished well for a holiday. Only you see it, and Diadi sends
 * nothing: you do, from your own WhatsApp. */
import { apiRequest } from "./client";
import type { OccasionMark, OccasionPage, OccasionSummary } from "./types";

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
