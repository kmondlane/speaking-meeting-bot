import { nextTime } from "@/components/partners/keep-in-mind";
import type { ComingUpItem } from "@/lib/api/types";

/** An item with its place in the list, worked out in the reader's own calendar. */
export interface Placed {
  item: ComingUpItem;
  /** The day or time it happens. Null for what is waiting now. */
  when: Date | null;
}

export interface Section {
  title: string;
  items: Placed[];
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

/** Someone is waiting on you: a message to answer, or a call they asked for.
 * A goal you meant to do, a quiet stretch and a new insight are not that. */
function waitsOnYou({ type, kind }: ComingUpItem): boolean {
  return type === "open_thread" && kind !== "goal";
}

function time(iso?: string | null): number {
  return iso ? new Date(iso).getTime() : 0;
}

/** A message about today, still unanswered, while today lasts. Home shows
 * these first, on their own, so they aren't missed. */
export function isForToday(item: ComingUpItem, now: Date): boolean {
  return Boolean(item.today && item.ends_at && new Date(item.ends_at) > now);
}

/** What is for today, newest first. */
export function forToday(items: ComingUpItem[], now: Date): Placed[] {
  return items
    .filter((item) => isForToday(item, now))
    .sort((a, b) => time(b.at) - time(a.at))
    .map((item) => ({ item, when: null }));
}

/** The whole list: today, what's waiting and the days just ahead, then what's
 * new or worth a look, then what's further off. Messages about today aren't in
 * it: Home shows them above everything (forToday). One whose day is over is
 * left out until the next answer says what it is now. */
export function inOrder(items: ComingUpItem[], now: Date): Section[] {
  const today = startOfDay(now);
  const dated: Placed[] = [];
  const waiting: Placed[] = [];
  for (const item of items) {
    if (item.today) continue;
    if (item.type === "date" && item.date) {
      const when = nextTime({ date: item.date, yearly: item.yearly }, today);
      if (when && daysBetween(today, when) <= DATES_AHEAD_DAYS) dated.push({ item, when });
    } else if (item.type === "call") {
      const when = item.stage === "live" ? now : new Date(item.at ?? NaN);
      // The time of a call that never happened isn't coming up any more.
      if (when >= today) dated.push({ item, when });
    } else if (item.type !== "date") {
      waiting.push({ item, when: null });
    }
  }
  const live = ({ item }: Placed) => Number(item.stage === "live");
  dated.sort((a, b) => live(b) - live(a) || (a.when?.getTime() ?? 0) - (b.when?.getTime() ?? 0));
  waiting.sort((a, b) => time(b.item.at) - time(a.item.at));
  const insights = waiting.filter(({ item }) => item.type === "insight");
  const others = waiting.filter(({ item }) => item.type !== "insight" && !waitsOnYou(item));
  const within = (from: number, to: number) =>
    dated.filter(({ when }) => {
      const days = when ? daysBetween(today, when) : 0;
      return days >= from && days <= to;
    });
  return [
    { title: "Today", items: within(0, 0) },
    { title: "Waiting for you", items: waiting.filter(({ item }) => waitsOnYou(item)) },
    { title: "Next 7 days", items: within(1, 7) },
    { title: "New from your chats", items: insights },
    { title: "Worth a look", items: others },
    { title: "Later", items: within(8, Infinity) },
  ].filter((section) => section.items.length > 0);
}
