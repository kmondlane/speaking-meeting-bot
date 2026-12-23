"use client";

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { getProfile, parseError } from "@/lib/api";
import type { Profile } from "@/lib/api/types";

function minutesWords(minutes: number): string {
  if (minutes < 60) return `${minutes} min`;
  const hours = Math.floor(minutes / 60);
  const rest = minutes % 60;
  return rest ? `${hours} h ${rest} min` : `${hours} h`;
}

function countsOf(profile: Profile) {
  const c = profile.counts;
  return [
    { label: "Calls held", value: String(c.talks_held) },
    { label: "Time in calls", value: minutesWords(c.minutes_talked) },
    { label: "People", value: String(c.people) },
    {
      label: "Agreements",
      value: String(c.agreements),
      note: c.agreements ? `${c.follow_ups_done} done` : undefined,
    },
  ];
}

/** Counted from your calls, with the way to all of them. */
export function SoFar() {
  const { data, error } = useQuery({ queryKey: ["profile"], queryFn: getProfile });
  return (
    <section aria-label="So far" className="rounded-3xl bg-card p-5 shadow-sm">
      <h2 className="text-xs font-bold uppercase tracking-widest text-muted-foreground">So far</h2>
      {error && (
        <p role="alert" className="mt-2 text-sm text-destructive">
          {parseError(error).message}
        </p>
      )}
      {data && (
        <dl className="mt-3 grid grid-cols-2 gap-3">
          {countsOf(data).map((item) => (
            <div key={item.label} className="rounded-2xl border p-4">
              <dt className="text-xs font-bold uppercase tracking-widest text-muted-foreground">{item.label}</dt>
              <dd className="mt-1 font-serif text-2xl" data-testid={`count-${item.label}`}>
                {item.value}
                {item.note && <span className="ml-2 font-sans text-sm text-muted-foreground">{item.note}</span>}
              </dd>
            </div>
          ))}
        </dl>
      )}
      <Link
        href="/talks"
        className="mt-2 inline-flex min-h-11 items-center text-sm font-bold text-foreground underline underline-offset-4"
      >
        All your calls
      </Link>
    </section>
  );
}
