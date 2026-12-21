import type { ActivityDay } from "@/lib/api/types";

export interface Day {
  date: Date;
  messages: number;
  calls: number;
  /** 0 for nothing, then 1 to 4: how busy, against your own days. */
  level: 0 | 1 | 2 | 3 | 4;
}

/** How many weeks the graph shows, the one we're in included. */
export const WEEKS = 53;

function keyOf(d: Date): string {
  const two = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())}`;
}

/**
 * Every day of the past year of whole weeks, Sunday first, up to today. How
 * busy a day was is measured against your own active days, in quarters, so a
 * quiet life and a busy one both show their shape.
 */
export function yearOf(active: ActivityDay[], today: Date): Day[] {
  const kept = new Map(active.map((day) => [day.date, day]));
  const totals = active.map((day) => day.messages + day.calls).sort((a, b) => a - b);
  const cuts = [0.25, 0.5, 0.75].map((q) => totals[Math.floor(q * (totals.length - 1))] ?? 0);
  const days: Day[] = [];
  const before = (WEEKS - 1) * 7 + today.getDay();
  for (let ago = before; ago >= 0; ago--) {
    // By the calendar, not by hours, so a clock change skips no day.
    const date = new Date(today.getFullYear(), today.getMonth(), today.getDate() - ago);
    const { messages = 0, calls = 0 } = kept.get(keyOf(date)) ?? {};
    const total = messages + calls;
    const level = total === 0 ? 0 : 1 + cuts.filter((cut) => total > cut).length;
    days.push({ date, messages, calls, level: level as Day["level"] });
  }
  return days;
}

function plural(n: number, one: string): string {
  return `${n.toLocaleString()} ${one}${n === 1 ? "" : "s"}`;
}

/** "12 messages, 1 call", or "No messages or calls". */
export function countsOf({ messages, calls }: { messages: number; calls: number }): string {
  const parts = [
    ...(messages > 0 ? [plural(messages, "message")] : []),
    ...(calls > 0 ? [plural(calls, "call")] : []),
  ];
  return parts.join(", ") || "No messages or calls";
}

/** The weeks where a month starts, for the labels along the top. */
export function monthsOf(days: Day[]): { week: number; name: string }[] {
  const out: { week: number; name: string }[] = [];
  for (let week = 0; week * 7 < days.length; week++) {
    const date = days[week * 7]!.date;
    const before = week > 0 ? days[(week - 1) * 7]!.date : null;
    if (before?.getMonth() !== date.getMonth()) {
      out.push({ week, name: date.toLocaleDateString(undefined, { month: "short" }) });
    }
  }
  // A month with only a week or two at the start has no room for its name,
  // and neither does one that starts in the last week.
  if (out[1] && out[1].week - out[0]!.week < 3) out.shift();
  return out.filter(({ week }) => week < WEEKS - 1);
}
