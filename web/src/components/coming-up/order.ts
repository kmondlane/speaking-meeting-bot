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

/** Among what's waiting: someone is waiting on you, then what you meant to do,
 * then what's only good to know. */
function rank({ type, kind }: ComingUpItem): number {
  if (type === "insight") return 2;
  return type === "open_thread" && kind !== "goal" ? 0 : 1;
}

function time(iso?: string | null): number {
  return iso ? new Date(iso).getTime() : 0;
}

/** The whole list, soonest first: today, what's waiting, then what's ahead. */
export function inOrder(items: ComingUpItem[], now: Date): Section[] {
  const today = startOfDay(now);
  const dated: Placed[] = [];
  const waiting: Placed[] = [];
  for (const item of items) {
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
  waiting.sort((a, b) => rank(a.item) - rank(b.item) || time(b.item.at) - time(a.item.at));
  const within = (from: number, to: number) =>
    dated.filter(({ when }) => {
      const days = when ? daysBetween(today, when) : 0;
      return days >= from && days <= to;
    });
  return [
    { title: "Today", items: within(0, 0) },
    { title: "Waiting for you", items: waiting },
    { title: "Next 7 days", items: within(1, 7) },
    { title: "Later", items: within(8, Infinity) },
  ].filter((section) => section.items.length > 0);
}
