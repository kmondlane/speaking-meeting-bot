/** What needs your attention, across everyone. Only you see it. */
import { apiRequest } from "./client";
import type { ComingUp } from "./types";

export function listComingUp(): Promise<ComingUp> {
  // This page knows the card for who needs a look (app/coming_up_routes.py). One
  // from before it doesn't say so, and isn't sent any.
  return apiRequest<ComingUp>("/coming-up", { headers: { "X-Diadi-Shows": "needs-a-look" } });
}

/** You've seen this insight, so it's no longer news. */
export function markInsightSeen(partnerId: string, insightId: string): Promise<void> {
  return apiRequest<void>(
    `/coming-up/${encodeURIComponent(partnerId)}/insights/${encodeURIComponent(insightId)}/seen`,
    { method: "POST" },
  );
}
