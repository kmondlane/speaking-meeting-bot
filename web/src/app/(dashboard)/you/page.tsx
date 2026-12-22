"use client";

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, ArrowRight, Settings } from "lucide-react";
import { getProfile, parseError } from "@/lib/api";
import type { Profile, ProfileTalk } from "@/lib/api/types";
import { invitePath } from "@/lib/call-links";

/**
 * Your profile, after the Stitch "User HQ" screens (user_hq_profile_1,
 * diadi_home_hub_1), counted from your talks.
 *
 * Left out of the designs: pronouns, the "Diadi Pro" badge and a bio (Diadi
 * keeps none of these), "Relational insights" with scores ("rose by 14%":
 * Diadi has no scores), and the reflection journal and its entries (there's
 * no journal; your recent talks and their recaps stand in for it).
 */

const STATUS_WORDS: Record<string, string> = {
  draft: "Being set up",
  pending_consent: "Waiting for a yes",
  ready: "Ready",
  in_progress: "Happening now",
  paused: "Paused",
  ended: "Ended",
};

function initials(name: string | null): string {
  if (!name) return "You";
  const letters = name
    .split(/\s+/)
    .filter(Boolean)
    .map((part) => part[0]?.toUpperCase() ?? "");
  return letters.slice(0, 2).join("") || "You";
}

function minutesWords(minutes: number): string {
  if (minutes < 60) return `${minutes} min`;
  const hours = Math.floor(minutes / 60);
  const rest = minutes % 60;
  return rest ? `${hours} h ${rest} min` : `${hours} h`;
}

function talkHref(talk: ProfileTalk): string {
  return talk.role === "invitee" && talk.invite_token
    ? invitePath(talk.invite_token)
    : `/talks/${encodeURIComponent(talk.talk_id)}`;
}

function Counts({ profile }: { profile: Profile }) {
  const c = profile.counts;
  const items = [
    { label: "Calls held", value: String(c.talks_held) },
    { label: "Time in calls", value: minutesWords(c.minutes_talked) },
    { label: "People", value: String(c.people) },
    {
      label: "Agreements",
      value: String(c.agreements),
      note: c.agreements ? `${c.follow_ups_done} done` : undefined,
    },
  ];
  return (
    <section aria-label="So far" className="mt-8">
      <h2 className="font-serif text-2xl">So far</h2>
      <dl className="mt-4 grid grid-cols-2 gap-3">
        {items.map((item) => (
          <div key={item.label} className="rounded-3xl bg-card p-4 shadow-sm">
            <dt className="text-xs font-bold uppercase tracking-widest text-muted-foreground">{item.label}</dt>
            <dd className="mt-1 font-serif text-2xl" data-testid={`count-${item.label}`}>
              {item.value}
              {item.note && <span className="ml-2 font-sans text-sm text-muted-foreground">{item.note}</span>}
            </dd>
          </div>
        ))}
      </dl>
    </section>
  );
}

function DateChip({ iso }: { iso: string }) {
  const date = new Date(iso);
  return (
    <span
      aria-hidden="true"
      className="flex h-14 w-14 shrink-0 flex-col items-center justify-center rounded-2xl border bg-background text-center"
    >
      <span className="text-[10px] font-semibold uppercase text-muted-foreground">
        {date.toLocaleDateString(undefined, { month: "short" })}
      </span>
      <span className="font-serif text-lg leading-none">{date.getDate()}</span>
    </span>
  );
}

export default function YouPage() {
  const { data, error, isLoading } = useQuery({ queryKey: ["profile"], queryFn: getProfile });

  return (
    <div className="page page-wide">
      <header className="flex items-center justify-between">
        <Link
          href="/hub"
          aria-label="Back to home"
          className="flex h-11 w-11 items-center justify-center rounded-full bg-card shadow-sm hover:bg-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          <ArrowLeft className="h-5 w-5" aria-hidden="true" />
        </Link>
        <Link
          href="/settings"
          aria-label="Settings"
          className="flex h-11 w-11 items-center justify-center rounded-full bg-card shadow-sm hover:bg-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          <Settings className="h-5 w-5" aria-hidden="true" />
        </Link>
      </header>

      {error && (
        <p role="alert" className="mt-6 text-destructive">
          {parseError(error).message}
        </p>
      )}
      {isLoading && <p className="mt-6 text-muted-foreground">Loading…</p>}
      {data && (
        // On a laptop: you and your counts on the left, your calls on the right.
        <div className="lg:mt-4 lg:grid lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)] lg:grid-rows-[auto_1fr] lg:items-start lg:gap-x-10">
          <div className="min-w-0 lg:row-span-2">
          <div className="mt-4 flex flex-col items-center text-center lg:mt-0">
            <span
              aria-hidden="true"
              className="flex h-28 w-28 items-center justify-center rounded-full bg-primary/15 font-serif text-3xl text-primary ring-4 ring-background"
            >
              {initials(data.name)}
            </span>
            <h1 className="mt-4 font-serif text-3xl font-bold">{data.name || "You"}</h1>
            {data.email && <p className="text-sm text-muted-foreground">{data.email}</p>}
            {!data.signed_in && (
              <Link href="/account" className="mt-2 text-sm font-medium text-foreground underline underline-offset-4 hover:text-primary">
                Sign in to keep this on any device
              </Link>
            )}
          </div>

          <Counts profile={data} />
          </div>

          <section aria-label="Coming up" className="mt-8 min-w-0 lg:col-start-2 lg:mt-0">
            <h2 className="font-serif text-2xl">Coming up</h2>
            {data.active.length === 0 ? (
              <p className="mt-3 text-sm text-muted-foreground">No calls set up.</p>
            ) : (
              <ul className="-mx-4 mt-4 flex snap-x gap-3 overflow-x-auto px-4 pb-2 lg:mx-0 lg:grid lg:grid-cols-2 lg:overflow-visible lg:px-0">
                {data.active.map((talk) => (
                  <li key={talk.talk_id} className="w-64 shrink-0 snap-start lg:w-auto">
                    <Link
                      href={talkHref(talk)}
                      className="flex h-full flex-col rounded-3xl bg-card p-5 shadow-sm hover:shadow-md focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                    >
                      <span className="w-fit rounded-full bg-muted px-3 py-1 text-xs font-bold uppercase tracking-widest text-foreground">
                        {STATUS_WORDS[talk.status] ?? talk.status}
                      </span>
                      <span className="mt-3 font-serif text-lg">{talk.goal}</span>
                      <span className="mt-auto pt-3 text-sm text-muted-foreground">with {talk.other_name}</span>
                    </Link>
                  </li>
                ))}
              </ul>
            )}
          </section>

          <section aria-label="Recent calls" className="mt-8 min-w-0 lg:col-start-2">
            <h2 className="font-serif text-2xl">Recent calls</h2>
            {data.recent.length === 0 ? (
              <p className="mt-3 text-sm text-muted-foreground">Calls you&apos;ve had will show here, with their recaps.</p>
            ) : (
              <ul className="mt-4 space-y-3">
                {data.recent.map((talk) => (
                  <li key={talk.talk_id}>
                    <Link
                      href={talkHref(talk)}
                      className="flex items-center gap-4 rounded-3xl bg-card p-4 shadow-sm hover:shadow-md focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                    >
                      <DateChip iso={talk.when} />
                      <span className="min-w-0 flex-1">
                        <span className="block truncate font-medium">{talk.goal}</span>
                        <span className="block text-sm text-muted-foreground">with {talk.other_name} · Recap</span>
                      </span>
                      <ArrowRight className="h-4 w-4 shrink-0 text-muted-foreground" aria-hidden="true" />
                    </Link>
                  </li>
                ))}
              </ul>
            )}
          </section>
        </div>
      )}
    </div>
  );
}
