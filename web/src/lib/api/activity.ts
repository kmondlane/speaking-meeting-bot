/** Messages and calls per day, across everyone. Only you see it. */
import { apiRequest } from "./client";
import type { Activity } from "./types";

/** The reader's own time zone; some browsers can't say ("Etc/Unknown"). */
function timeZone(): string {
  const zone = Intl.DateTimeFormat().resolvedOptions().timeZone;
  return zone && zone !== "Etc/Unknown" ? zone : "UTC";
}

export function getActivity(): Promise<Activity> {
  return apiRequest<Activity>(`/activity?tz=${encodeURIComponent(timeZone())}`);
}
