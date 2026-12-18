"use client";

import * as React from "react";
import Link from "next/link";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowRight, CalendarClock, Compass, Loader2, MessageCircle, RefreshCw, Route } from "lucide-react";
import { cn } from "@/lib/utils";
import { ApiError, getPartnerJourney, parseError, syncChatHistory } from "@/lib/api";
import type { ChatAnalysis, HealthStatus, PartnerDetail, PartnerTalk } from "@/lib/api/types";
import { OnlyYou, usePartnerAnalysis } from "./analysis";
import { since, usePartnerHistory } from "./profile";

/**
 * The partner profile as a dashboard: what used to sit one or two taps away
 * (growth path, journey, chat history, the next talk's preparation) shows
 * here in short, each panel opening onto its full page. Everything is read
 * from the app's own APIs; health stays in words, and anything made from
 * your chat comes from the analysis endpoint, which answers only the person
 * who brought the chat in.
 */

const DOT: Record<HealthStatus, string> = {
  steady: "bg-status-active",
  needs_care: "bg-status-warning",
  strained: "bg-status-error",
  too_early: "bg-muted-foreground/50",
};

const UPCOMING = new Set(["draft", "pending_consent", "ready"]);

function dayOf(iso: string): string {
  return new Date(iso).toLocaleDateString(undefined, { day: "numeric", month: "short" });
}

function longDate(iso: string): string {
  return new Date(iso).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
}

/** A dashboard card: a small heading, its summary, and the way to the full page. */
function Panel({
  id,
  title,
  icon,
  more,
  children,
  className,
}: {
  id: string;
  title: string;
  icon: React.ReactNode;
  more?: { href: string; label: string };
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <section
      aria-labelledby={id}
      className={cn("flex min-w-0 flex-col rounded-[1.5rem] border border-border/60 bg-card p-5 shadow-sm", className)}
    >
      <h2 id={id} className="flex items-center gap-2 font-sans text-xs font-bold uppercase tracking-widest text-secondary">
        {icon}
        {title}
      </h2>
      <div className="mt-3 flex-1 space-y-3">{children}</div>
      {more && (
        <Link
          href={more.href}
          className="-mb-2 mt-3 inline-flex min-h-11 items-center gap-1 self-start text-sm font-bold text-foreground underline-offset-4 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          {more.label}
          <ArrowRight className="h-4 w-4" aria-hidden="true" />
        </Link>
      )}
    </section>
  );
}

/** A panel's place while its answer is on the way, so the page doesn't jump. */
function PanelLoading({ label }: { label: string }) {
  return (
    <div
      role="status"
      aria-label={label}
      className="h-48 animate-pulse rounded-[1.5rem] bg-muted motion-reduce:animate-none"
    />
  );
}

/** A panel whose answer didn't arrive: say so, and offer another try. */
function PanelError({ what, onRetry, retrying }: { what: string; onRetry: () => void; retrying: boolean }) {
  return (
    <div role="alert" className="space-y-1 text-sm">
      <p className="text-muted-foreground">Diadi couldn&apos;t load {what} just now.</p>
      <button
        type="button"
        onClick={onRetry}
        disabled={retrying}
        className="inline-flex min-h-11 items-center gap-1.5 font-bold text-foreground underline-offset-4 hover:underline disabled:cursor-not-allowed disabled:opacity-60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
      >
        <RefreshCw className={cn("h-4 w-4", retrying && "animate-spin")} aria-hidden="true" />
        Try again
      </button>
    </div>
  );
}

/**
 * A failed request worth showing. "Not found" isn't: that is the answer for
 * anyone but the person who brought the chat in, and they get no panel.
 */
function failed(error: unknown): boolean {
  return error != null && !(error instanceof ApiError && error.status === 404);
}

function firstNameOf(name: string): string {
  return name.trim().split(/\s+/)[0] || name;
}

/** Counts at a glance, each from the partner or chat history APIs. */
export function AtAGlance({ partner }: { partner: PartnerDetail }) {
  const historyQuery = usePartnerHistory(partner);
  const history = historyQuery.data;
  const openFollowUps = partner.talks.reduce((sum, t) => sum + t.open_follow_ups, 0);
  const items: { label: string; value: string; note?: string }[] = [
    { label: "Talks together", value: String(partner.talk_count) },
    { label: "Last talk", value: partner.last_talk_at ? since(partner.last_talk_at) : "None yet" },
    {
      label: "To follow up",
      value: String(openFollowUps),
      note: partner.unread_follow_ups > 0 ? `${partner.unread_follow_ups} new` : undefined,
    },
  ];
  if (history?.enabled && history.messages > 0) {
    items.push({ label: "WhatsApp messages", value: history.messages.toLocaleString() });
  }
  // Hold the fourth tile's place while the chat history is on its way.
  const waiting = historyQuery.isLoading;
  const four = items.length === 4 || waiting;
  return (
    <section aria-labelledby="glance-heading">
      <h2 id="glance-heading" className="sr-only">
        At a glance
      </h2>
      {/* The laptop's right column is narrow until the screen is wide:
          two tiles a row there, as on a phone. */}
      <dl
        className={cn(
          "grid grid-cols-2 gap-3",
          four ? "sm:grid-cols-4 lg:grid-cols-2 2xl:grid-cols-4" : "sm:grid-cols-3",
        )}
      >
        {items.map((item) => (
          <div key={item.label} className="min-w-0 rounded-[1.25rem] bg-card p-4 shadow-sm">
            <dt className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">{item.label}</dt>
            <dd
              className="mt-1 font-serif text-xl font-semibold leading-tight [overflow-wrap:anywhere]"
              data-testid={`glance-${item.label}`}
            >
              {item.value}
              {item.note && (
                <span className="ml-2 whitespace-nowrap font-sans text-sm font-semibold text-secondary">
                  {item.note}
                </span>
              )}
            </dd>
          </div>
        ))}
        {waiting && (
          <div
            aria-hidden="true"
            className="min-h-[5.25rem] animate-pulse rounded-[1.25rem] bg-muted motion-reduce:animate-none"
          />
        )}
      </dl>
    </section>
  );
}

/** The next talk not yet held, with its preparation (and tone check) one tap away. */
export function ComingUpPanel({ partner }: { partner: PartnerDetail }) {
  const next = [...partner.talks]
    .filter((t) => UPCOMING.has(t.status))
    .sort((a, b) => a.created_at.localeCompare(b.created_at))[0];
  if (!next) return null;
  const open = next.open_path || `/talks/${encodeURIComponent(next.id)}`;
  return (
    <Panel
      id="coming-up-heading"
      title="Coming up"
      icon={<CalendarClock className="h-4 w-4" aria-hidden="true" />}
      more={{ href: open, label: "Open the talk" }}
    >
      <p className="font-serif text-lg font-semibold leading-snug">{next.goal || next.title}</p>
      <p className="text-sm text-muted-foreground">{upcomingLine(next, partner.name)}</p>
      <Link
        href={`${open}/prepare`}
        className="flex min-h-11 items-center justify-between gap-3 rounded-2xl bg-primary/10 px-4 py-3 text-sm font-semibold text-foreground hover:bg-primary/15 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
      >
        <span>
          Get ready
          <span className="block text-xs font-normal text-muted-foreground">
            Where it could get hard, opening lines, and a tone check
          </span>
        </span>
        <ArrowRight className="h-4 w-4 shrink-0" aria-hidden="true" />
      </Link>
    </Panel>
  );
}

function upcomingLine(talk: PartnerTalk, name: string): string {
  if (talk.status === "ready") return `You're both ready · set up ${dayOf(talk.created_at)}`;
  if (talk.status === "pending_consent") return `Waiting for ${name} to accept · set up ${dayOf(talk.created_at)}`;
  return `Not sent yet · set up ${dayOf(talk.created_at)}`;
}

/** The growth path in short: the focus and the first steps. Yours alone. */
export function GrowthPanel({ partner }: { partner: PartnerDetail }) {
  const query = usePartnerAnalysis(partner);
  const analysis = query.data;
  if (query.isLoading) return <PanelLoading label="Loading the growth path" />;
  if (!analysis && failed(query.error)) {
    return (
      <Panel id="growth-heading" title="Growth path" icon={<Compass className="h-4 w-4" aria-hidden="true" />}>
        <PanelError what="the growth path" onRetry={() => query.refetch()} retrying={query.isFetching} />
      </Panel>
    );
  }
  if (analysis?.status !== "ready") return null;
  const steps = analysis.next_steps.filter((s) => s.title).slice(0, 2);
  if (!analysis.focus && steps.length === 0 && !analysis.proposed_goal) return null;
  const more = analysis.next_steps.length + (analysis.proposed_goal ? 1 : 0);
  return (
    <Panel
      id="growth-heading"
      title="Growth path"
      icon={<Compass className="h-4 w-4" aria-hidden="true" />}
      more={{ href: `/partners/${partner.id}/growth`, label: more > 0 ? "Steps and sources" : "See it all" }}
    >
      {analysis.focus && (
        <div>
          <p className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">Focus for now</p>
          <p className="mt-1 font-serif text-lg font-semibold leading-snug">{analysis.focus.title}</p>
          {analysis.focus.text && (
            <p className="mt-1 line-clamp-3 text-sm text-muted-foreground">{analysis.focus.text}</p>
          )}
        </div>
      )}
      {steps.length > 0 && (
        <div>
          <p className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">Next steps</p>
          <ol className="mt-1 space-y-1 text-sm" aria-label="Next steps">
            {steps.map((step, i) => (
              <li key={step.title ?? i} className="flex gap-2">
                <span className="font-semibold text-secondary">{i + 1}.</span>
                <span className="font-medium">{step.title}</span>
              </li>
            ))}
          </ol>
        </div>
      )}
      {!analysis.focus && steps.length === 0 && analysis.proposed_goal?.goal && (
        <p className="text-sm">
          A goal to propose: <span className="font-semibold">{analysis.proposed_goal.goal}</span>
        </p>
      )}
      <OnlyYou name={partner.name} analysis={analysis} />
    </Panel>
  );
}

/** The journey in short: the word after each recent linked talk, and moments from your chat. */
export function JourneyPanel({ partner }: { partner: PartnerDetail }) {
  const journey = useQuery({
    queryKey: ["journey", partner.id],
    queryFn: () => getPartnerJourney(partner.id),
    retry: false,
  });
  const analysis = usePartnerAnalysis(partner).data;
  const moments = analysis?.status === "ready" ? analysis.moments.length : 0;
  const points = journey.data?.points ?? [];
  const recent = points.slice(-5);
  const latest = points[points.length - 1];
  return (
    <Panel
      id="journey-heading"
      title="Journey"
      icon={<Route className="h-4 w-4" aria-hidden="true" />}
      more={{ href: `/partners/${partner.id}/journey`, label: "The whole journey" }}
    >
      {journey.isLoading ? (
        <div
          role="status"
          aria-label="Loading the journey"
          className="h-16 animate-pulse rounded-2xl bg-muted motion-reduce:animate-none"
        />
      ) : journey.isError ? (
        <PanelError what="the journey" onRetry={() => journey.refetch()} retrying={journey.isFetching} />
      ) : latest ? (
        <>
          <p className="text-sm text-muted-foreground">After your last linked talk</p>
          <p className="font-serif text-2xl font-semibold" data-testid="journey-latest">
            {latest.label}
          </p>
          <ol className="flex flex-wrap gap-x-4 gap-y-2" aria-label="Status after each recent talk">
            {recent.map((p) => (
              <li key={p.talk_id} className="flex items-center gap-1.5 text-xs">
                <span className={cn("h-2.5 w-2.5 rounded-full", DOT[p.status])} aria-hidden="true" />
                <span className="font-semibold">{p.label}</span>
                <span className="text-muted-foreground">{dayOf(p.created_at)}</span>
              </li>
            ))}
          </ol>
        </>
      ) : (
        <p className="text-sm text-muted-foreground">
          {partner.talk_count === 0
            ? `How things stand after each talk with ${partner.name} shows here.`
            : "No linked talks yet. Turn on “Remember our talks” on both sides to see how things stand over time."}
        </p>
      )}
      {moments > 0 && (
        <p className="text-sm">
          <span className="font-semibold">
            {moments} {moments === 1 ? "moment" : "moments"}
          </span>{" "}
          <span className="text-muted-foreground">from your chat, only for you</span>
        </p>
      )}
    </Panel>
  );
}

function minutes(value: number): string {
  return value < 60 ? `${value} min` : `${Math.round(value / 60)} h`;
}

/** Your WhatsApp history with someone: what's kept, the latest message, and sync in place. */
export function ChatPanel({ partner }: { partner: PartnerDetail }) {
  const queryClient = useQueryClient();
  const historyQuery = usePartnerHistory(partner);
  const history = historyQuery.data;
  const analysis = usePartnerAnalysis(partner).data;
  const sync = useMutation({
    mutationFn: () => syncChatHistory(partner.id),
    onSuccess: (data) => queryClient.setQueryData(["chat-history", partner.id], data),
  });
  // One sync at a time. The button's disabled state arrives a render after
  // the tap, so a second tap in between is stopped here.
  const syncing = React.useRef(false);
  const reading = history?.status === "queued" || history?.status === "reading";
  const startSync = () => {
    if (syncing.current || sync.isPending || reading) return;
    syncing.current = true;
    sync.mutate(undefined, {
      onSettled: () => {
        syncing.current = false;
      },
    });
  };
  // When a sync finishes, what was made from the chat is out of date.
  const wasReading = React.useRef(false);
  React.useEffect(() => {
    if (wasReading.current && !reading) {
      void queryClient.invalidateQueries({ queryKey: ["analysis", partner.id] });
    }
    wasReading.current = reading;
  }, [reading, partner.id, queryClient]);
  if (partner.source === "talk") return null;
  if (historyQuery.isLoading) return <PanelLoading label="Loading your WhatsApp history" />;
  if (!history && failed(historyQuery.error)) {
    return (
      <Panel id="chat-heading" title="WhatsApp history" icon={<MessageCircle className="h-4 w-4" aria-hidden="true" />}>
        <PanelError
          what="your WhatsApp history"
          onRetry={() => historyQuery.refetch()}
          retrying={historyQuery.isFetching}
        />
      </Panel>
    );
  }
  if (!history || !history.enabled) return null;
  const counts = analysis?.status === "ready" ? analysis.counts : null;
  return (
    <Panel
      id="chat-heading"
      title="WhatsApp history"
      icon={<MessageCircle className="h-4 w-4" aria-hidden="true" />}
      more={{ href: `/partners/${partner.id}/history`, label: "Chat history and exports" }}
    >
      {history.messages > 0 ? (
        <>
          <div className="flex flex-wrap items-end justify-between gap-x-3 gap-y-1">
            <p>
              <span className="font-serif text-2xl font-semibold" data-testid="chat-kept">
                {history.messages.toLocaleString()}
              </span>{" "}
              <span className="text-sm text-muted-foreground">
                {history.messages === 1 ? "message kept" : "messages kept"}
              </span>
            </p>
            {history.oldest_at && (
              <p className="whitespace-nowrap text-xs text-muted-foreground">
                Back to <span className="font-semibold text-foreground">{longDate(history.oldest_at)}</span>
              </p>
            )}
          </div>
          {history.latest_text && (
            <p className="rounded-2xl bg-muted/60 px-4 py-3 text-sm">
              <span className="block text-xs font-semibold text-muted-foreground">
                {history.latest_from_me ? "You" : partner.name}
                {history.latest_at ? ` · ${since(history.latest_at)}` : ""}
              </span>
              <span className="line-clamp-2">{history.latest_text}</span>
            </p>
          )}
          {counts && <ChatCounts counts={counts} name={firstNameOf(partner.name)} />}
        </>
      ) : (
        <p className="text-sm text-muted-foreground">No messages with {partner.name} kept yet.</p>
      )}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="flex items-center gap-1.5 text-xs text-muted-foreground">
          {history.live && (
            <span className="inline-flex items-center gap-1 font-bold text-secondary" data-testid="chat-live">
              <span aria-hidden="true" className="h-2 w-2 rounded-full bg-status-active" />
              Live ·
            </span>
          )}
          {syncLine(history.status, history.synced_at)}
        </p>
        {history.can_sync && (
          <button
            type="button"
            onClick={startSync}
            disabled={sync.isPending || reading}
            className="inline-flex min-h-11 items-center gap-1.5 rounded-full border border-border bg-card px-4 text-sm font-bold transition-colors hover:bg-muted disabled:cursor-not-allowed disabled:opacity-60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          >
            {sync.isPending || reading ? (
              <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
            ) : (
              <RefreshCw className="h-4 w-4" aria-hidden="true" />
            )}
            {reading ? "Syncing…" : "Sync again"}
          </button>
        )}
      </div>
      {sync.error && (
        <p role="alert" className="text-sm text-destructive">
          {parseError(sync.error).message}
        </p>
      )}
    </Panel>
  );
}

function syncLine(status: string | null, syncedAt: string | null): string {
  if (status === "queued" || status === "reading") return "Syncing now…";
  if (status === "failed") return "The last sync couldn't read this chat.";
  return syncedAt ? `Last synced ${since(syncedAt)}` : "Only you see this chat.";
}

/** Counted from the messages, no model; part of the read, so yours alone. */
function ChatCounts({ counts, name }: { counts: NonNullable<ChatAnalysis["counts"]>; name: string }) {
  const rows: [string, string][] = [
    ["From you · from " + name, `${counts.from_you.toLocaleString()} · ${counts.from_them.toLocaleString()}`],
    ["Who starts", `You ${counts.you_started} · ${name} ${counts.they_started}`],
  ];
  if (counts.your_reply_minutes != null && counts.their_reply_minutes != null) {
    rows.push(["Usual reply", `You ${minutes(counts.your_reply_minutes)} · ${name} ${minutes(counts.their_reply_minutes)}`]);
  }
  return (
    <dl className="space-y-1 text-sm" aria-label="Your chat, counted">
      {rows.map(([term, value]) => (
        <div key={term} className="flex flex-wrap justify-between gap-x-3">
          <dt className="text-muted-foreground">{term}</dt>
          <dd className="ml-auto min-w-0 text-right font-semibold [overflow-wrap:anywhere]">{value}</dd>
        </div>
      ))}
    </dl>
  );
}
