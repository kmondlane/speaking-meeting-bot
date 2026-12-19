"use client";

import * as React from "react";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { CalendarClock, ChevronLeft, ChevronRight, Plus, Radio, Search } from "lucide-react";
import { cn } from "@/lib/utils";
import { AccountAvatar } from "@/components/account";
import { InlineErrorFallback } from "@/components/error";
import { PersonPicture } from "@/components/partners";
import { listGoals, parseError } from "@/lib/api";
import type { GoalItem } from "@/lib/api/types";

/**
 * Events, after the Stitch Events screen (diadi_home_hub_5), built from your
 * own talks: the ones with a time, the ones happening now, and the times you
 * and the other person agreed for a talk not set up yet. No calendar sync:
 * nothing here comes from Google or Outlook. Left out of the design: the
 * Mediation / Prep / Reflection filters and solo "reflection" events, which
 * Diadi doesn't have.
 */

interface Event {
  item: GoalItem;
  at: Date;
  live: boolean;
}

function startOfDay(d: Date): Date {
  return new Date(d.getFullYear(), d.getMonth(), d.getDate());
}

function sameDay(a: Date, b: Date): boolean {
  return startOfDay(a).getTime() === startOfDay(b).getTime();
}

function addDays(d: Date, n: number): Date {
  const out = new Date(d);
  out.setDate(out.getDate() + n);
  return out;
}

function time(d: Date): string {
  return d.toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" });
}

function whenLine(event: Event, today: Date): string {
  if (event.live) return "Happening now";
  if (sameDay(event.at, today)) return `Today, ${time(event.at)}`;
  if (sameDay(event.at, addDays(today, 1))) return `Tomorrow, ${time(event.at)}`;
  return `${event.at.toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "short" })}, ${time(event.at)}`;
}

function toEvents(goals: GoalItem[], now: Date): Event[] {
  const today = startOfDay(now);
  return goals
    .flatMap((item): Event[] => {
      if (item.stage === "live") return [{ item, at: now, live: true }];
      if (!item.scheduled_at || item.stage === "done" || item.stage === "follow_up") return [];
      const at = new Date(item.scheduled_at);
      // Past times of talks that never happened aren't events any more.
      if (Number.isNaN(at.getTime()) || at < today) return [];
      return [{ item, at, live: false }];
    })
    .sort((a, b) => a.at.getTime() - b.at.getTime());
}

export default function EventsPage() {
  const { data, isLoading, error, refetch } = useQuery({ queryKey: ["goals"], queryFn: listGoals });
  const [now] = React.useState(() => new Date());
  const today = startOfDay(now);
  const [weekStart, setWeekStart] = React.useState(() => addDays(today, -today.getDay()));
  const [picked, setPicked] = React.useState<Date | null>(null);
  const [query, setQuery] = React.useState("");

  const words = query.trim().toLowerCase();
  const events = toEvents(data?.goals ?? [], now).filter(
    (e) =>
      (!words || e.item.goal.toLowerCase().includes(words) || e.item.partner_name.toLowerCase().includes(words)) &&
      (!picked || sameDay(e.at, picked)),
  );
  const allEvents = toEvents(data?.goals ?? [], now);
  const week = Array.from({ length: 7 }, (_, i) => addDays(weekStart, i));
  const weekEnd = addDays(today, 7 - today.getDay());

  const sections: { title: string; events: Event[] }[] = picked
    ? [{ title: picked.toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long" }), events }]
    : [
        { title: "Today", events: events.filter((e) => e.live || sameDay(e.at, today)) },
        { title: "This week", events: events.filter((e) => !e.live && e.at >= addDays(today, 1) && e.at < weekEnd) },
        { title: "Later", events: events.filter((e) => !e.live && e.at >= weekEnd) },
      ];

  return (
    <div className="page page-wide flex flex-col gap-6">
      <header className="flex items-center gap-3">
        <h1 className="mr-auto font-serif text-4xl font-bold">Events</h1>
        <Link
          href="/events/new"
          aria-label="Schedule a call"
          className="flex h-12 w-12 items-center justify-center rounded-full bg-card shadow-sm transition-colors hover:bg-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          <Plus className="h-6 w-6" aria-hidden="true" />
        </Link>
        <AccountAvatar />
      </header>

      {/* On a laptop: the week stays in view beside the list of calls. */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)] lg:items-start lg:gap-x-10">
        <div className="flex min-w-0 flex-col gap-6 lg:sticky lg:top-10">
          <label className="relative block">
            <span className="sr-only">Search events</span>
            <Search className="absolute left-5 top-1/2 h-5 w-5 -translate-y-1/2 text-muted-foreground" aria-hidden="true" />
            <input
              type="search"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search calls or people…"
              className="min-h-14 w-full rounded-full border border-border bg-card pl-14 pr-5 text-base shadow-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
            />
          </label>

          <section aria-label="Week">
            <div className="flex items-center justify-between">
              <p className="font-serif text-sm font-bold uppercase tracking-widest text-muted-foreground">
                {weekStart.toLocaleDateString(undefined, { month: "long", year: "numeric" })}
              </p>
              <div className="flex items-center gap-1">
                <button
                  type="button"
                  aria-label="Previous week"
                  onClick={() => setWeekStart(addDays(weekStart, -7))}
                  className="flex h-11 w-11 items-center justify-center rounded-full hover:bg-muted"
                >
                  <ChevronLeft className="h-5 w-5" aria-hidden="true" />
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setWeekStart(addDays(today, -today.getDay()));
                    setPicked(null);
                  }}
                  className="min-h-11 px-2 text-sm font-semibold text-foreground underline underline-offset-4 hover:text-primary"
                >
                  Today
                </button>
                <button
                  type="button"
                  aria-label="Next week"
                  onClick={() => setWeekStart(addDays(weekStart, 7))}
                  className="flex h-11 w-11 items-center justify-center rounded-full hover:bg-muted"
                >
                  <ChevronRight className="h-5 w-5" aria-hidden="true" />
                </button>
              </div>
            </div>
            <ol className="mt-2 grid grid-cols-7 gap-1">
              {week.map((d) => {
                const isPicked = picked && sameDay(picked, d);
                const isToday = sameDay(d, today);
                const busy = allEvents.some((e) => sameDay(e.at, d));
                return (
                  <li key={d.toISOString()}>
                    <button
                      type="button"
                      aria-pressed={!!isPicked}
                      aria-label={`${d.toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long" })}${busy ? ", has calls" : ""}`}
                      onClick={() => setPicked(isPicked ? null : d)}
                      className="flex w-full flex-col items-center gap-1 rounded-2xl py-2 hover:bg-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                    >
                      <span className={cn("text-xs", isToday ? "font-bold text-foreground" : "text-muted-foreground")}>
                        {d.toLocaleDateString(undefined, { weekday: "short" })}
                      </span>
                      <span
                        className={cn(
                          "flex h-10 w-10 items-center justify-center rounded-full text-base font-semibold",
                          isPicked ? "bg-foreground text-background" : isToday ? "bg-primary text-primary-foreground" : "",
                        )}
                      >
                        {d.getDate()}
                      </span>
                      <span className={cn("h-1.5 w-1.5 rounded-full", busy ? "bg-primary" : "bg-transparent")} aria-hidden="true" />
                    </button>
                  </li>
                );
              })}
            </ol>
          </section>
        </div>

        <div className="flex min-w-0 flex-col gap-6">
          {isLoading && <div className="h-40 animate-pulse rounded-[2rem] bg-muted" aria-busy="true" />}
          {error && <InlineErrorFallback message={parseError(error).message} onRetry={() => refetch()} />}

          {data &&
            sections.map((section) => (
              <section key={section.title} aria-label={section.title} className="space-y-4">
                <h2 className="font-serif text-3xl font-semibold">{section.title}</h2>
                {section.events.length === 0 ? (
                  <p className="text-sm text-muted-foreground">Nothing scheduled.</p>
                ) : (
                  <ul className="space-y-4">
                    {section.events.map((event) => (
                      <li key={event.item.id}>
                        <EventCard event={event} today={today} />
                      </li>
                    ))}
                  </ul>
                )}
              </section>
            ))}

          {data && allEvents.length === 0 && (
            <p className="rounded-[2rem] border border-dashed border-border p-6 text-center text-sm text-muted-foreground">
              Calls with a time show up here. Give your next call a time when you set it up.
            </p>
          )}
        </div>
      </div>
    </div>
  );
}

function EventCard({ event, today }: { event: Event; today: Date }) {
  const { item } = event;
  const action =
    event.live || (sameDay(event.at, today) && item.talk_status === "ready")
      ? { label: "Join", primary: true }
      : item.stage === "asked"
        ? { label: "See the request", primary: false }
        : { label: "Open call", primary: false };
  return (
    <article aria-label={`${item.goal} with ${item.partner_name}`} className="rounded-[2rem] bg-card p-6 shadow-sm">
      <p className="flex items-center gap-2 text-sm font-semibold text-primary">
        <span className="flex h-9 w-9 items-center justify-center rounded-full bg-primary/10">
          {event.live ? (
            <Radio className="h-4 w-4" aria-hidden="true" />
          ) : (
            <CalendarClock className="h-4 w-4" aria-hidden="true" />
          )}
        </span>
        <span data-testid="event-when">{whenLine(event, today)}</span>
      </p>
      <div className="mt-3 flex items-start gap-3">
        <PersonPicture partnerId={item.partner_id} name={item.partner_name} className="h-10 w-10 text-base" />
        <h3 className="min-w-0 flex-1 self-center font-serif text-xl font-bold [overflow-wrap:anywhere]">
          {item.goal} <span className="font-sans text-base font-normal text-muted-foreground">with {item.partner_name}</span>
        </h3>
      </div>
      <p className="mt-1 text-sm text-muted-foreground">
        {item.stage === "asked"
          ? "The time you agreed. The call isn't set up yet."
          : item.talk_status === "pending_consent"
            ? `Waiting for ${item.partner_name} to accept`
            : item.talk_status === "paused"
              ? "Paused"
              : item.talk_status === "draft"
                ? "Not sent yet"
                : "Ready to start"}
      </p>
      <Link
        href={item.open_path}
        className={cn(
          "mt-4 flex min-h-12 w-full items-center justify-center rounded-full text-base font-bold transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
          action.primary
            ? "bg-primary text-primary-foreground hover:bg-secondary"
            : "border border-border bg-card hover:bg-muted",
        )}
      >
        {action.label}
      </Link>
    </article>
  );
}
