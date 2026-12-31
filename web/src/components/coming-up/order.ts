import { nextTime } from "@/components/partners/keep-in-mind";
import type { ComingUpItem } from "@/lib/api/types";

/** The parts of Home beside the feed, each at its own address (/hub?area=later). */
export const AREAS = [
  { id: "today", title: "Today" },
  { id: "waiting-for-you", title: "Waiting for you" },
  { id: "next-7-days", title: "Next 7 days" },
  { id: "new-from-your-chats", title: "New from your chats" },
  { id: "worth-a-look", title: "Worth a look" },
  { id: "later", title: "Later" },
] as const;

export type AreaId = (typeof AREAS)[number]["id"];

/** An item with its area, worked out in the reader's own calendar. */
export interface Placed {
  item: ComingUpItem;
  area: AreaId;
  /** The day or time it happens. Null for what is waiting now. */
  when: Date | null;
}

/** Birthdays and plans further off than this don't need attention yet. */
const DATES_AHEAD_DAYS = 60;

export function startOfDay(d: Date): Date {
  return new Date(d.getFullYear(), d.getMonth(), d.getDate());
}

/** Whole days from one day to another, whatever the clocks did in between. */
export function daysBetween(from: Date, to: Date): number {
  return Math.round((startOfDay(to).getTime() - startOfDay(from).getTime()) / 86_400_000);
}

/** Which day-area a date or a call is in. DAYS_AHEAD in core/feed.py agrees. */
function areaOfDay(when: Date, now: Date): AreaId {
  const days = daysBetween(now, when);
  return days <= 0 ? "today" : days <= 7 ? "next-7-days" : "later";
}

/** Null for what isn't coming up any more, or not yet. */
function place(item: ComingUpItem, now: Date): Placed | null {
  const today = startOfDay(now);
  switch (item.type) {
    case "date": {
      const when = item.date ? nextTime({ date: item.date, yearly: item.yearly }, today) : null;
      if (!when || daysBetween(today, when) > DATES_AHEAD_DAYS) return null;
      return { item, area: areaOfDay(when, now), when };
    }
    case "call": {
      const when = item.stage === "live" ? now : new Date(item.at ?? NaN);
      // The time of a call that never happened isn't coming up any more.
      return when >= today ? { item, area: areaOfDay(when, now), when } : null;
    }
    case "insight":
      return { item, area: "new-from-your-chats", when: null };
    case "open_thread":
      // A message about today is for today, while today lasts. Once it is over
      // it's left out until the next answer says what it is now.
      if (item.today) {
        const lasts = item.ends_at && new Date(item.ends_at) > now;
        return lasts ? { item, area: "today", when: null } : null;
      }
      // Someone is waiting on you: a message to answer, or a call they asked
      // for. A goal you meant to act on is not that.
      return { item, area: item.kind === "goal" ? "worth-a-look" : "waiting-for-you", when: null };
    default:
      return { item, area: "worth-a-look", when: null };
  }
}

/** The feed, in the order the server gave it (core/feed.py). An area is the
 * part of the same list that belongs to it, in the same order. */
export function inPlace(items: ComingUpItem[], now: Date): Placed[] {
  return items.flatMap((item) => place(item, now) ?? []);
}

/**
 * What stays the same card. Someone's unanswered message is one card, whichever
 * of their messages it quotes; one that is suddenly about today is a new one,
 * so it isn't missed further down. A tense exchange stays one when it goes
 * quiet as well.
 */
export function keyOf({ item }: Placed): string {
  if (item.kind === "message") return `${item.partner_id}:${item.today ? "today" : "message"}`;
  if (item.type === "unsettled" || item.type === "drifting") return `${item.partner_id}:look`;
  return `${item.partner_id}:${item.type}:${item.id}`;
}
