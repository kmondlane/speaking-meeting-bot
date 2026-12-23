"use client";

import * as React from "react";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { ArrowRight, ChevronDown, Lock, MessageCircle, MessagesSquare, Phone, Video } from "lucide-react";
import { cn } from "@/lib/utils";
import { getPartnerJourney } from "@/lib/api";
import type {
  AnalysisPoint,
  ChatAnalysis,
  HealthStatus,
  JourneyPoint,
  PartnerDetail,
  WhatsAppCall,
} from "@/lib/api/types";
import { OnlyYou, Sources, usePartnerAnalysis } from "./analysis";
import { PanelError } from "./dashboard";

/**
 * The whole journey, open at the bottom of the partner profile. Styled after
 * the Stitch "History" timeline (partner_profile_david_27) and the cards of
 * the newest profile (stitch_diadi_home_hub (2)). The "Health Journey" (_21)
 * line chart of a percentage is replaced by the status word after each linked
 * talk. The moments from your chat, and when they called you on WhatsApp,
 * are yours alone; Email and Calendar
 * entries aren't built. The chat's counts are in the WhatsApp history panel.
 */

const DOT: Record<HealthStatus, string> = {
  flourishing: "bg-status-flourishing",
  steady: "bg-status-active",
  needs_care: "bg-status-warning",
  strained: "bg-status-error",
  too_early: "bg-muted-foreground/40",
  not_shown: "bg-muted-foreground/40",
};

type Entry =
  | { kind: "talk"; at: string; point: JourneyPoint }
  | { kind: "moment"; at: string; point: AnalysisPoint }
  | { kind: "whatsapp-call"; at: string; video: boolean };

function monthOf(iso: string): string {
  return new Date(iso).toLocaleDateString(undefined, { month: "long", year: "numeric" });
}

function dayOf(iso: string): string {
  return new Date(iso).toLocaleDateString(undefined, { day: "numeric", month: "short" });
}

function timeOf(iso: string): string {
  return new Date(iso).toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" });
}

/** Calls and chat moments together, newest first, under their months. */
function byMonth(
  points: JourneyPoint[],
  calls: WhatsAppCall[],
  read?: ChatAnalysis,
): { month: string; entries: Entry[] }[] {
  const entries: Entry[] = [
    ...points.map((point): Entry => ({ kind: "talk", at: point.created_at, point })),
    ...(read?.moments ?? []).flatMap((point): Entry[] => {
      const first = point.cites.map((c) => read?.quotes[c]?.sent_at).filter(Boolean).sort()[0];
      return first ? [{ kind: "moment", at: first, point }] : [];
    }),
    ...calls.map((call): Entry => ({ kind: "whatsapp-call", ...call })),
  ].sort((a, b) => new Date(b.at).getTime() - new Date(a.at).getTime());

  const months: { month: string; entries: Entry[] }[] = [];
  for (const entry of entries) {
    const month = monthOf(entry.at);
    const last = months[months.length - 1];
    if (last && last.month === month) last.entries.push(entry);
    else months.push({ month, entries: [entry] });
  }
  return months;
}

/** How long the page may take to load its cards when opened at #journey. */
const FOLLOW_MS = 10_000;

export function Journey({ partner }: { partner: PartnerDetail }) {
  const [open, setOpen] = React.useState(true);
  const section = React.useRef<HTMLElement>(null);
  const journey = useQuery({
    queryKey: ["journey", partner.id],
    queryFn: () => getPartnerJourney(partner.id),
    retry: false,
  });
  // The journey's old address leads here. The cards above load after the
  // browser has looked for #journey and push it down, so stay with it while
  // the page grows, until the person moves or the page has had time to load.
  React.useEffect(() => {
    if (window.location.hash !== "#journey") return;
    const go = () => section.current?.scrollIntoView();
    const watch = new ResizeObserver(go);
    const moves = ["wheel", "touchstart", "pointerdown", "keydown"] as const;
    const stop = () => {
      watch.disconnect();
      window.clearTimeout(timer);
      moves.forEach((m) => window.removeEventListener(m, stop));
    };
    const timer = window.setTimeout(stop, FOLLOW_MS);
    moves.forEach((m) => window.addEventListener(m, stop, { passive: true }));
    watch.observe(document.body);
    go();
    return stop;
  }, []);

  return (
    <section ref={section} id="journey" aria-labelledby="journey-heading" className="scroll-mt-24 space-y-5">
      <div className="flex items-end justify-between gap-4">
        <div className="min-w-0">
          <h2 id="journey-heading" className="font-serif text-2xl font-bold">
            Journey
          </h2>
          <p className="mt-1 text-sm text-muted-foreground [overflow-wrap:anywhere]">
            You and {partner.name}, over time.
          </p>
        </div>
        <button
          type="button"
          aria-expanded={open}
          aria-controls="journey-body"
          aria-label={open ? "Hide the journey" : "Show the journey"}
          onClick={() => setOpen((v) => !v)}
          className="inline-flex min-h-11 shrink-0 items-center gap-1 text-sm font-bold text-secondary underline-offset-4 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          {open ? "Hide" : "Show"}
          <ChevronDown className={cn("h-4 w-4 transition-transform", open && "rotate-180")} aria-hidden="true" />
        </button>
      </div>
      <div id="journey-body" hidden={!open}>
        {journey.data ? (
          <Timeline partner={partner} points={journey.data.points} calls={journey.data.whatsapp_calls} />
        ) : journey.isError ? (
          <PanelError what="the journey" onRetry={() => journey.refetch()} retrying={journey.isFetching} />
        ) : (
          <div
            role="status"
            aria-label="Loading the journey"
            className="h-48 animate-pulse rounded-2xl bg-muted motion-reduce:animate-none"
          />
        )}
      </div>
    </section>
  );
}

function Timeline({
  partner,
  points,
  calls,
}: {
  partner: PartnerDetail;
  points: JourneyPoint[];
  calls: WhatsAppCall[];
}) {
  const { data: analysis } = usePartnerAnalysis(partner);
  const read = analysis?.status === "ready" ? analysis : undefined;
  const latest = points[points.length - 1];
  const months = byMonth(points, calls, read);

  return (
    <div className="grid gap-8 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)] lg:items-start lg:gap-x-10">
      <section aria-labelledby="journey-status-heading" className="min-w-0 rounded-2xl bg-card p-5 shadow-card">
        <h3
          id="journey-status-heading"
          className="font-sans text-xs font-bold uppercase tracking-widest text-muted-foreground"
        >
          After each call that counts
        </h3>
        {latest ? (
          <>
            <p className="mt-2 font-serif text-3xl font-bold" data-testid="journey-now">
              {latest.label}
            </p>
            <ol className="mt-5 flex items-start gap-2 overflow-x-auto pb-1" aria-label="Status after each call">
              {points.map((p) => (
                <li key={p.talk_id} className="flex min-w-16 flex-col items-center gap-2 text-center">
                  <span className={cn("h-3 w-3 rounded-full", DOT[p.status])} aria-hidden="true" />
                  <span className="text-[11px] font-semibold leading-tight">{p.label}</span>
                  <span className="text-[11px] text-muted-foreground">{dayOf(p.created_at)}</span>
                </li>
              ))}
            </ol>
          </>
        ) : (
          <p className="mt-3 text-sm text-muted-foreground">
            {partner.talk_count === 0
              ? `Once you and ${partner.name} have calls you've both agreed Diadi may remember, how things stood after each shows here.`
              : "None of your calls count towards your status yet. Turn on “Remember our calls” on both sides to see this."}
          </p>
        )}
      </section>

      <section aria-labelledby="journey-moments-heading" className="min-w-0 space-y-5">
        <h3 id="journey-moments-heading" className="font-serif text-xl font-bold">
          What happened
        </h3>
        {months.length === 0 ? (
          <p className="rounded-2xl border border-dashed border-border p-5 text-center text-sm text-muted-foreground">
            Nothing to show yet.
          </p>
        ) : (
          <ol className="relative space-y-8 before:absolute before:bottom-0 before:left-1 before:top-2 before:w-0.5 before:bg-gradient-to-b before:from-border before:via-border before:to-transparent">
            {months.map(({ month, entries }, m) => (
              <li key={month} className="relative">
                <h4 className="flex items-center gap-3 font-sans text-xs font-bold uppercase tracking-widest text-muted-foreground">
                  <span
                    className={cn(
                      "h-2.5 w-2.5 rounded-full ring-4 ring-background",
                      m === 0 ? "bg-primary" : "bg-muted-foreground/40",
                    )}
                    aria-hidden="true"
                  />
                  {month}
                </h4>
                <ul className="ml-6 mt-4 space-y-4 sm:ml-9">
                  {entries.map((entry, i) =>
                    entry.kind === "talk" ? (
                      <TalkEntry key={entry.point.talk_id} point={entry.point} />
                    ) : entry.kind === "whatsapp-call" ? (
                      <WhatsAppCallEntry key={`call-${i}`} at={entry.at} video={entry.video} name={partner.name} />
                    ) : (
                      <MomentEntry
                        key={`moment-${i}`}
                        at={entry.at}
                        point={entry.point}
                        analysis={read as ChatAnalysis}
                        name={partner.name}
                      />
                    ),
                  )}
                </ul>
              </li>
            ))}
          </ol>
        )}
        {calls.length > 0 && (
          <p className="flex items-start gap-1.5 text-xs text-muted-foreground">
            <Lock className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
            <span>
              Only you see the WhatsApp calls. Diadi sees when {partner.name} calls you, but not whether you answered or
              when you call them.
            </span>
          </p>
        )}
        {read && read.moments.length > 0 && <OnlyYou name={partner.name} analysis={read} />}
      </section>
    </div>
  );
}

/** Where an entry comes from, and its day: the top line of every card. */
function EntryTop({ icon, source, at }: { icon: React.ReactNode; source: string; at: string }) {
  return (
    <span className="flex items-center justify-between gap-2">
      <span className="flex items-center gap-2 text-xs font-bold">
        {icon}
        {source}
      </span>
      <span className="text-xs font-semibold text-muted-foreground">{dayOf(at)}</span>
    </span>
  );
}

function TalkEntry({ point }: { point: JourneyPoint }) {
  return (
    <li>
      <Link
        href={point.open_path}
        className="block rounded-2xl border border-primary/10 bg-primary/5 p-4 shadow-card transition-colors hover:border-primary/30 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
      >
        <EntryTop
          icon={
            <span className="flex h-6 w-6 items-center justify-center rounded-full bg-primary text-primary-foreground">
              <MessagesSquare className="h-3.5 w-3.5" aria-hidden="true" />
            </span>
          }
          source="Diadi call"
          at={point.created_at}
        />
        <span className="mt-2 block font-serif text-lg font-bold leading-snug [overflow-wrap:anywhere]">
          {point.title}
        </span>
        <span className="mt-1 block text-sm text-muted-foreground">Afterwards: {point.label}</span>
        <span className="mt-2 flex items-center gap-1 text-xs font-bold text-secondary">
          Open the call
          <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
        </span>
      </Link>
    </li>
  );
}

function WhatsAppCallEntry({ at, video, name }: { at: string; video: boolean; name: string }) {
  const Icon = video ? Video : Phone;
  return (
    <li className="rounded-2xl border border-border/50 bg-card p-4 shadow-card" data-testid="whatsapp-call">
      <EntryTop
        icon={
          <span className="flex h-6 w-6 items-center justify-center rounded-full bg-status-active/10 text-status-active">
            <Icon className="h-3.5 w-3.5" aria-hidden="true" />
          </span>
        }
        source="WhatsApp call"
        at={at}
      />
      <span className="mt-2 block font-semibold [overflow-wrap:anywhere]">{name} called you</span>
      <span className="mt-1 block text-sm text-muted-foreground">
        {video ? "Video" : "Voice"} call, {timeOf(at)}
      </span>
    </li>
  );
}

function MomentEntry({
  at,
  point,
  analysis,
  name,
}: {
  at: string;
  point: AnalysisPoint;
  analysis: ChatAnalysis;
  name: string;
}) {
  return (
    <li className="rounded-2xl border border-border/50 bg-card p-4 shadow-card" data-testid="moment">
      <EntryTop
        icon={
          <span className="flex h-6 w-6 items-center justify-center rounded-full bg-status-active/10 text-status-active">
            <MessageCircle className="h-3.5 w-3.5" aria-hidden="true" />
          </span>
        }
        source="WhatsApp"
        at={at}
      />
      <span className="mt-2 block font-semibold [overflow-wrap:anywhere]">{point.title}</span>
      <span className="mt-1 block text-sm text-muted-foreground [overflow-wrap:anywhere]">{point.text}</span>
      <Sources point={point} analysis={analysis} name={name} />
    </li>
  );
}
