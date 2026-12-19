/** What needs your attention, across everyone. Only you see it. */
import { apiRequest } from "./client";
import type { ComingUp } from "./types";

export function listComingUp(): Promise<ComingUp> {
  return apiRequest<ComingUp>("/coming-up");
}

/** You've seen this insight, so it's no longer news. */
export function markInsightSeen(partnerId: string, insightId: string): Promise<void> {
  return apiRequest<void>(
    `/coming-up/${encodeURIComponent(partnerId)}/insights/${encodeURIComponent(insightId)}/seen`,
    { method: "POST" },
  );
}
