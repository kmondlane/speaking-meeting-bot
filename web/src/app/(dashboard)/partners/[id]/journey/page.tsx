"use client";

import * as React from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, MessageCircle, MessagesSquare } from "lucide-react";
import { cn } from "@/lib/utils";
import { getPartner, getPartnerJourney } from "@/lib/api";
import type { AnalysisPoint, ChatAnalysis, ChatCounts, HealthStatus, PartnerDetail } from "@/lib/api/types";
import { AnalysisState, OnlyYou, Sources, usePartnerAnalysis } from "@/components/partners/analysis";

/**
 * The journey, after the Stitch "Health Journey" (partner_profile_david_21)
 * and "History" (_27) screens. The design's line chart of a percentage is
 * replaced by the status word after each linked talk, and its "+5%" shifts by
 * what happened. The moments from your chat, and its counts, are yours alone;
 * Email and Calendar entries aren't built.
 */

const DOT: Record<HealthStatus, string> = {
  steady: "bg-status-active",
  needs_care: "bg-status-warning",
  strained: "bg-status-error",
  too_early: "bg-muted-foreground/40",
};

type Entry =
  | { kind: "talk"; at: string; title: string; label: string; status: HealthStatus; href: string }
  | { kind: "moment"; at: string; point: AnalysisPoint };

function monthOf(iso: string): string {
  return new Date(iso).toLocaleDateString(undefined, { month: "long", year: "numeric" });
}

function dayOf(iso: string): string {
  return new Date(iso).toLocaleDateString(undefined, { day: "numeric", month: "short" });
}

export default function JourneyPage() {
  const { id } = useParams<{ id: string }>();
  const partner = useQuery({ queryKey: ["partners", id], queryFn: () => getPartner(id) });
  const journey = useQuery({ queryKey: ["journey", id], queryFn: () => getPartnerJourney(id) });
  const name = partner.data?.name ?? journey.data?.name ?? "them";

  return (
    <div className="mx-auto flex max-w-md flex-col gap-8 p-4 pb-24 md:p-8">
      <header className="flex items-center justify-between">
        <Link
          href={`/partners/${id}`}
          aria-label={`Back to ${name}`}
          className="flex h-11 w-11 items-center justify-center rounded-full bg-card shadow-sm transition-colors hover:bg-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          <ArrowLeft className="h-5 w-5" aria-hidden="true" />
        </Link>
        <span className="h-11 w-11" aria-hidden="true" />
      </header>
      <div className="-mt-6">
        <h1 className="font-serif text-4xl font-bold leading-tight">Journey</h1>
        <p className="mt-2 text-sm text-muted-foreground">You and {name}, over time.</p>
      </div>
      {partner.data && journey.data && <Timeline partner={partner.data} points={journey.data.points} />}
    </div>
  );
}

function Timeline({
  partner,
  points,
}: {
  partner: PartnerDetail;
  points: { talk_id: string; created_at: string; title: string; label: string; status: HealthStatus; open_path: string }[];
}) {
  const { data: analysis } = usePartnerAnalysis(partner);
  const read = analysis?.status === "ready" ? analysis : undefined;
  const latest = points[points.length - 1];

  const entries: Entry[] = [
    ...points.map(
      (p): Entry => ({ kind: "talk", at: p.created_at, title: p.title, label: p.label, status: p.status, href: p.open_path }),
    ),
    ...(read?.moments ?? []).flatMap((point): Entry[] => {
      const first = point.cites.map((c) => read?.quotes[c]?.sent_at).filter(Boolean).sort()[0];
      return first ? [{ kind: "moment", at: first, point }] : [];
    }),
  ].sort((a, b) => b.at.localeCompare(a.at));

  const months: { month: string; entries: Entry[] }[] = [];
  for (const entry of entries) {
    const month = monthOf(entry.at);
    const last = months[months.length - 1];
    if (last && last.month === month) last.entries.push(entry);
    else months.push({ month, entries: [entry] });
  }

  return (
    <>
      <section aria-labelledby="status-heading" className="rounded-[2rem] bg-card p-6 shadow-[0_8px_30px_rgba(0,0,0,0.06)]">
        <h2 id="status-heading" className="text-xs font-bold uppercase tracking-widest text-muted-foreground">
          After each linked talk
        </h2>
        {points.length === 0 ? (
          <p className="mt-3 text-sm text-muted-foreground">
            {partner.talk_count === 0
              ? `Once you and ${partner.name} have talks you've both agreed Diadi can link, how things stood after each shows here.`
              : "None of your talks are linked yet. Turn on “Remember our talks” on both sides to see this."}
          </p>
        ) : (
          <>
            <p className="mt-2 font-serif text-3xl font-bold" data-testid="journey-now">
              {latest?.label}
            </p>
            <ol className="mt-5 flex items-end gap-2 overflow-x-auto pb-1" aria-label="Status after each talk">
              {points.map((p) => (
                <li key={p.talk_id} className="flex min-w-16 flex-col items-center gap-2 text-center">
                  <span className={cn("h-3 w-3 rounded-full", DOT[p.status])} aria-hidden="true" />
                  <span className="text-[11px] font-semibold leading-tight">{p.label}</span>
                  <span className="text-[11px] text-muted-foreground">{dayOf(p.created_at)}</span>
                </li>
              ))}
            </ol>
          </>
        )}
      </section>

      <AnalysisState partner={partner} analysis={analysis} />
      {read?.counts && <Counts counts={read.counts} name={partner.name} />}

      <section aria-labelledby="moments-heading" className="space-y-4">
        <h2 id="moments-heading" className="font-serif text-2xl font-bold">
          What happened
        </h2>
        {months.length === 0 ? (
          <p className="rounded-[2rem] border border-dashed border-border p-5 text-center text-sm text-muted-foreground">
            Nothing to show yet.
          </p>
        ) : (
          <ol className="space-y-6 border-l-2 border-border pl-5">
            {months.map(({ month, entries }) => (
              <li key={month}>
                <h3 className="-ml-[1.7rem] flex items-center gap-3 text-xs font-bold uppercase tracking-widest text-muted-foreground">
                  <span className="h-3 w-3 rounded-full bg-primary" aria-hidden="true" />
                  {month}
                </h3>
                <ul className="mt-3 space-y-3">
                  {entries.map((entry, i) =>
                    entry.kind === "talk" ? (
                      <li key={`t${i}`}>
                        <Link
                          href={entry.href}
                          className="block rounded-[1.5rem] border border-border/50 bg-muted/40 p-4 transition-colors hover:bg-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                        >
                          <span className="flex items-center justify-between gap-2 text-sm font-semibold text-secondary">
                            <span className="flex items-center gap-2">
                              <MessagesSquare className="h-4 w-4" aria-hidden="true" />
                              Diadi talk
                            </span>
                            <span className="text-xs font-normal text-muted-foreground">{dayOf(entry.at)}</span>
                          </span>
                          <span className="mt-1 block font-serif text-lg font-bold">{entry.title}</span>
                          <span className="block text-sm text-muted-foreground">Afterwards: {entry.label}</span>
                        </Link>
                      </li>
                    ) : (
                      <li key={`m${i}`} className="rounded-[1.5rem] border border-border/50 bg-card p-4" data-testid="moment">
                        <span className="flex items-center justify-between gap-2 text-sm font-semibold">
                          <span className="flex items-center gap-2">
                            <MessageCircle className="h-4 w-4 text-status-active" aria-hidden="true" />
                            WhatsApp
                          </span>
                          <span className="text-xs font-normal text-muted-foreground">{dayOf(entry.at)}</span>
                        </span>
                        <span className="mt-1 block font-semibold">{entry.point.title}</span>
                        <span className="block text-sm text-muted-foreground">{entry.point.text}</span>
                        <Sources point={entry.point} analysis={read as ChatAnalysis} name={partner.name} />
                      </li>
                    ),
                  )}
                </ul>
              </li>
            ))}
          </ol>
        )}
        {read && read.moments.length > 0 && <OnlyYou name={partner.name} analysis={read} />}
      </section>
    </>
  );
}

function minutes(value: number): string {
  if (value < 60) return `${value} min`;
  const hours = Math.round(value / 60);
  return `${hours} h`;
}

/** Counted from the messages, no model: yours alone, like the chat. */
function Counts({ counts, name }: { counts: ChatCounts; name: string }) {
  const rows: [string, string][] = [
    ["Messages", `${counts.from_you.toLocaleString()} from you · ${counts.from_them.toLocaleString()} from ${name}`],
    ["Who starts", `You ${counts.you_started} · ${name} ${counts.they_started}`],
  ];
  if (counts.your_reply_minutes != null || counts.their_reply_minutes != null) {
    rows.push([
      "Usual reply",
      [
        counts.your_reply_minutes != null ? `you ${minutes(counts.your_reply_minutes)}` : null,
        counts.their_reply_minutes != null ? `${name} ${minutes(counts.their_reply_minutes)}` : null,
      ]
        .filter(Boolean)
        .join(" · "),
    ]);
  }
  return (
    <section aria-labelledby="counts-heading" className="rounded-[2rem] bg-card p-6 shadow-sm">
      <h2 id="counts-heading" className="text-xs font-bold uppercase tracking-widest text-muted-foreground">
        Your chat, counted
      </h2>
      <dl className="mt-3 space-y-2 text-sm">
        {rows.map(([term, value]) => (
          <div key={term} className="flex justify-between gap-3">
            <dt className="text-muted-foreground">{term}</dt>
            <dd className="text-right font-semibold">{value}</dd>
          </div>
        ))}
      </dl>
    </section>
  );
}
