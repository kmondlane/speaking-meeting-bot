"use client";

import * as React from "react";
import Link from "next/link";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ArrowRight, CalendarClock, Loader2, RefreshCw } from "lucide-react";
import { cn } from "@/lib/utils";
import { ApiError, parseError, syncChatHistory } from "@/lib/api";
import type { ChatAnalysis, PartnerDetail, PartnerTalk } from "@/lib/api/types";
import { exportAge } from "@/components/partners/export-age";
import { Fold } from "@/components/ui/fold";
import { OnlyYou, usePartnerAnalysis } from "./analysis";
import { since, usePartnerHistory } from "./profile";

/**
 * Parts of the partner profile: what used to sit one or two taps away
 * (growth path, chat history, the next talk's preparation) shows here in
 * short, each opening onto its full page. Everything is read
 * from the app's own APIs; health stays in words, and anything made from
 * your chat comes from the analysis endpoint, which answers only the person
 * who brought the chat in.
 */

const UPCOMING = new Set(["draft", "pending_consent", "ready"]);

function dayOf(iso: string): string {
  return new Date(iso).toLocaleDateString(undefined, { day: "numeric", month: "short" });
}

function longDate(iso: string): string {
  return new Date(iso).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
}

/** The way from a card or a fold to the full page. */
const MORE =
  "inline-flex min-h-11 items-center gap-1 self-start text-sm font-bold text-foreground underline-offset-4 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring";

/** A card: a small heading, its summary, and the way to the full page. */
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
          className={cn("-mb-2 mt-3", MORE)}
        >
          {more.label}
          <ArrowRight className="h-4 w-4" aria-hidden="true" />
        </Link>
      )}
    </section>
  );
}

/** A panel whose answer didn't arrive: say so, and offer another try. */
export function PanelError({ what, onRetry, retrying }: { what: string; onRetry: () => void; retrying: boolean }) {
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
      more={{ href: open, label: "Open the call" }}
    >
      {/* Its goal is listed with the goals above; don't say it twice. */}
      <p className="font-serif text-lg font-semibold leading-snug">
        {next.title || `A call with ${firstNameOf(partner.name)}`}
      </p>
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

/** How two goals are told apart: the words, not the spacing or the case. */
function same(goal: string): string {
  return goal.trim().replace(/\s+/g, " ").toLowerCase();
}

/**
 * The growth path in short, folded under the goals: the focus and the first
 * steps. A step whose goal is already shown above (`shown`) isn't said again.
 * Yours alone.
 */
export function GrowthSteps({ partner, shown }: { partner: PartnerDetail; shown: string[] }) {
  const query = usePartnerAnalysis(partner);
  const analysis = query.data;
  if (!analysis && failed(query.error)) {
    return <PanelError what="the growth path" onRetry={() => query.refetch()} retrying={query.isFetching} />;
  }
  if (analysis?.status !== "ready") return null;
  if (!analysis.focus && analysis.next_steps.length === 0 && !analysis.proposed_goal) return null;
  const taken = new Set(shown.map(same));
  const isNew = (goal?: string | null) => !goal || !taken.has(same(goal));
  const steps = analysis.next_steps.filter((s) => s.title && isNew(s.goal)).slice(0, 2);
  const proposed = analysis.proposed_goal?.goal;
  return (
    <Fold
      headingId="growth-heading"
      title="Growth path"
      level="h3"
      summary={analysis.focus?.title ?? "Steps from your chat"}
      bodyClassName="space-y-3 rounded-[1.5rem] bg-card p-5 shadow-sm"
    >
      {analysis.focus && (
        <div>
          <p className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">Focus for now</p>
          <p className="mt-1 font-serif text-lg font-semibold leading-snug">{analysis.focus.title}</p>
          {analysis.focus.text && <p className="mt-1 text-sm text-muted-foreground">{analysis.focus.text}</p>}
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
      {!analysis.focus && steps.length === 0 && proposed && isNew(proposed) && (
        <p className="text-sm">
          A goal for you two: <span className="font-semibold">{proposed}</span>
        </p>
      )}
      <OnlyYou name={partner.name} analysis={analysis} />
      <Link href={`/partners/${partner.id}/growth`} className={MORE}>
        Steps and sources
        <ArrowRight className="h-4 w-4" aria-hidden="true" />
      </Link>
    </Fold>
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
  if (historyQuery.isLoading) return <Fold headingId="chat-heading" title="WhatsApp history" summary="Loading…" />;
  if (!history && failed(historyQuery.error)) {
    return (
      <Fold headingId="chat-heading" title="WhatsApp history" summary="Couldn't load" attention>
        <PanelError
          what="your WhatsApp history"
          onRetry={() => historyQuery.refetch()}
          retrying={historyQuery.isFetching}
        />
      </Fold>
    );
  }
  if (!history || !history.enabled) return null;
  const counts = analysis?.status === "ready" ? analysis.counts : null;
  const stopped = history.status === "failed";
  const kept = `${history.messages.toLocaleString()} ${history.messages === 1 ? "message" : "messages"} kept`;
  return (
    <Fold
      headingId="chat-heading"
      title="WhatsApp history"
      summary={stopped ? `The last sync didn't work · ${kept}` : kept}
      // A chat that stopped syncing is not left folded away.
      attention={stopped || sync.isError}
      bodyClassName="space-y-3 rounded-[1.5rem] bg-card p-5 shadow-sm"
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
          {!history.from_phone && history.exported_at
            ? exportAge(history.exported_at, history.newest_at)
            : syncLine(history.status, history.synced_at)}
        </p>
        {!history.from_phone && history.exported_at && (
          <Link
            href={`/partners/${partner.id}/history/export`}
            className="inline-flex min-h-11 items-center text-sm font-bold text-foreground underline underline-offset-4"
          >
            Add a newer export
          </Link>
        )}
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
      <Link
        href={`/partners/${partner.id}/history`}
        className={MORE}
      >
        Chat history and exports
        <ArrowRight className="h-4 w-4" aria-hidden="true" />
      </Link>
    </Fold>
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
  const replies = [
    counts.your_reply_minutes != null ? `You ${minutes(counts.your_reply_minutes)}` : null,
    counts.their_reply_minutes != null ? `${name} ${minutes(counts.their_reply_minutes)}` : null,
  ].filter(Boolean);
  if (replies.length > 0) rows.push(["Usual reply", replies.join(" · ")]);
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
