import type { ActivityDay, DayTone, MediaKind } from "@/lib/api/types";

export interface Day {
  date: Date;
  messages: number;
  media: ActivityDay["media"];
  reactions: number;
  calls: number;
  /** How things stood that day, on average; null when Diadi can't say. */
  tone: DayTone | null;
  standing: ActivityDay["standing"];
  /** 0 for nothing, then 1 to 4: how busy, against your own days. */
  level: 0 | 1 | 2 | 3 | 4;
}

/** How many days the graph shows, today included; as in core/activity.py. */
export const DAYS = 90;

function keyOf(d: Date): string {
  const two = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())}`;
}

/**
 * Every one of the past 90 days, oldest first, up to today. How busy a
 * day was is measured against your own active days, in quarters, so a quiet
 * life and a busy one both show their shape. Messages and calls make it: a
 * photo is one of the messages already, and a reaction is too slight to count
 * as one, so a day with nothing else is the smallest there is.
 */
export function recentDays(active: ActivityDay[], today: Date): Day[] {
  const kept = new Map(active.map((day) => [day.date, day]));
  const totals = active
    .map((day) => day.messages + day.calls)
    .filter((total) => total > 0)
    .sort((a, b) => a - b);
  const cuts = [0.25, 0.5, 0.75].map((q) => totals[Math.floor(q * (totals.length - 1))] ?? 0);
  const days: Day[] = [];
  for (let ago = DAYS - 1; ago >= 0; ago--) {
    // By the calendar, not by hours, so a clock change skips no day.
    const date = new Date(today.getFullYear(), today.getMonth(), today.getDate() - ago);
    const {
      messages = 0,
      media = {},
      reactions = 0,
      calls = 0,
      tone = null,
      standing = {},
    } = kept.get(keyOf(date)) ?? {};
    const total = messages + calls;
    const level =
      total + reactions === 0 ? 0 : 1 + (total && cuts.filter((cut) => total > cut).length);
    days.push({
      date,
      messages,
      media,
      reactions,
      calls,
      tone,
      standing,
      level: level as Day["level"],
    });
  }
  return days;
}

/** Each kind of file, as one of them is called. In the order they're shown. */
export const MEDIA: readonly { kind: MediaKind; one: string }[] = [
  { kind: "image", one: "photo" },
  { kind: "video", one: "video" },
  { kind: "voice", one: "voice note" },
  { kind: "sticker", one: "sticker" },
  { kind: "document", one: "document" },
  { kind: "other", one: "other file" },
];

/** "3 photos, 1 voice note", or "" when there were none. */
export function filesOf(media: Partial<Record<MediaKind, number>>): string {
  return MEDIA.flatMap(({ kind, one }) => (media[kind] ? [plural(media[kind], one)] : [])).join(", ");
}

export function plural(n: number, one: string): string {
  return `${n.toLocaleString()} ${one}${n === 1 ? "" : "s"}`;
}

/** "12 messages, 2 reactions, 1 call", or "No messages or calls". */
export function countsOf({
  messages,
  reactions,
  calls,
}: Pick<Day, "messages" | "reactions" | "calls">): string {
  const parts = [
    ...(messages > 0 ? [plural(messages, "message")] : []),
    ...(reactions > 0 ? [plural(reactions, "reaction")] : []),
    ...(calls > 0 ? [plural(calls, "call")] : []),
  ];
  return parts.join(", ") || "No messages or calls";
}

/** Worst to best, as the wreaths on People name them. */
export const TONES: readonly { tone: DayTone; name: string }[] = [
  { tone: "strained", name: "Strained" },
  { tone: "needs_care", name: "Needs care" },
  { tone: "steady", name: "Steady" },
  { tone: "flourishing", name: "Flourishing" },
];

/**
 * How a day stood in words: "Steady", or with more than one person "Steady on
 * average" and what it's the average of, "1 needs care, 2 flourishing".
 */
export function toneOf({ tone, standing }: Pick<Day, "tone" | "standing">): {
  name: string;
  people: string | null;
} {
  const found = TONES.find((t) => t.tone === tone);
  if (!found) return { name: "Too early to tell how things stood", people: null };
  const each = TONES.filter((t) => standing[t.tone]);
  const count = each.reduce((sum, t) => sum + (standing[t.tone] ?? 0), 0);
  if (count < 2) return { name: found.name, people: null };
  const people = each.map((t) => `${standing[t.tone]} ${t.name.toLowerCase()}`).join(", ");
  return { name: `${found.name} on average`, people };
}

/** Weeks run Sunday to Saturday, so the first is often a part of one. */
export function weeksOf(days: Day[]): number {
  return Math.ceil(((days[0]?.date.getDay() ?? 0) + days.length) / 7);
}

/** The weeks where a month starts, for the labels along the top. */
export function monthsOf(days: Day[]): { week: number; name: string }[] {
  const out: { week: number; name: string }[] = [];
  const weeks = weeksOf(days);
  const skipped = days[0]?.date.getDay() ?? 0;
  const startOf = (week: number) => days[Math.max(0, week * 7 - skipped)]!.date;
  for (let week = 0; week < weeks; week++) {
    const date = startOf(week);
    const before = week > 0 ? startOf(week - 1) : null;
    if (before?.getMonth() !== date.getMonth()) {
      out.push({ week, name: date.toLocaleDateString(undefined, { month: "short" }) });
    }
  }
  // A month with only a week at the start has no room for its name,
  // and neither does one that starts in the last week.
  if (out[1] && out[1].week - out[0]!.week < 2) out.shift();
  return out.filter(({ week }) => week < weeks - 1);
}
