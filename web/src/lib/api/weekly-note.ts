/** The weekly note's switch, for someone signed in. */
import { apiRequest } from "./client";
import type { WeeklyNote } from "./types";

export function getWeeklyNote(): Promise<WeeklyNote> {
  return apiRequest<WeeklyNote>("/me/weekly-note");
}

export function setWeeklyNote(on: boolean): Promise<WeeklyNote> {
  // Monday morning is worked out in this browser's time zone.
  const time_zone = Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
  return apiRequest<WeeklyNote>("/me/weekly-note", { method: "PUT", body: { on, time_zone } });
}
