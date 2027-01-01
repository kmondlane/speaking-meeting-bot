"use client";

import * as React from "react";
import { useRouter } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ChevronDown, Lightbulb, Lock, RefreshCw } from "lucide-react";
import { cn } from "@/lib/utils";
import { refreshStatuses } from "@/hooks/use-people-changes";
import {
  getPartnerAnalysis,
  hideKeepInMind,
  parseError,
  readPartnerChatAgain,
  unhideKeepInMind,
} from "@/lib/api";
import type { ChatAnalysis, CitedMessage, PartnerDetail } from "@/lib/api/types";
import type { Away } from "./keep-parts";
import { NOT_RIGHT_BUTTON } from "./not-right";

/**
 * What Diadi makes of your chat with someone: only the person who brought the
 * chat in ever sees it. Every point opens onto the messages it comes from.
 */

/** Read by the call setup screen: a goal to start with, kept off the URL. */
export const GOAL_DRAFT_KEY = (partnerId: string) => `diadi-goal-draft:${partnerId}`;

export function usePartnerAnalysis(partner: Pick<PartnerDetail, "id" | "source">) {
  return useQuery({
    queryKey: ["analysis", partner.id],
    queryFn: () => getPartnerAnalysis(partner.id),
    // Someone known only from talks has no chat of yours to read.
    enabled: partner.source !== "talk",
    retry: false,
    refetchInterval: (query) => {
      const data = query.state.data;
      return data && (data.status === "reading" || data.updating) ? 2000 : false;
    },
  });
}

export function useStartTalkWithGoal(partnerId: string) {
  const router = useRouter();
  return (goal?: string | null) => {
    try {
      if (goal) window.sessionStorage.setItem(GOAL_DRAFT_KEY(partnerId), goal);
      else window.sessionStorage.removeItem(GOAL_DRAFT_KEY(partnerId));
    } catch {
      // Private browsing without storage: the call just starts without it.
    }
    router.push(`/talks/new?partner=${encodeURIComponent(partnerId)}`);
  };
}

function shortDate(iso: string): string {
  return new Date(iso).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
}

function shortTime(iso: string): string {
  return new Date(iso).toLocaleString(undefined, {
    day: "numeric",
    month: "short",
    hour: "numeric",
    minute: "2-digit",
  });
}

/** "From 2 messages", opening onto those messages. A suggested message also
 * carries `around`: the stretch of conversation it comes from, both sides, so
 * you see what you wrote too. The cited messages stand out in it; one Diadi
 * keeps out of what it shows (health and the like) is there without its
 * words. */
export function Sources({
  point,
  analysis,
  name,
  className,
}: {
  point: { cites: string[]; around?: string[] };
  analysis: { quotes: Record<string, CitedMessage> };
  name: string;
  className?: string;
}) {
  const [open, setOpen] = React.useState(false);
  const id = React.useId();
  const pick = (ids: string[]) =>
    ids.flatMap((c) => {
      const quote = analysis.quotes[c];
      return quote ? [{ id: c, ...quote, cited: point.cites.includes(c) }] : [];
    });
  const quotes = pick(point.cites);
  if (quotes.length === 0) return null;
  const stretch = pick(point.around ?? []);
  const conversation = stretch.length > quotes.length && stretch.some((q) => q.cited);
  const shown = conversation ? stretch : quotes;
  return (
    <div className={className}>
      <button
        type="button"
        aria-expanded={open}
        aria-controls={id}
        onClick={() => setOpen((v) => !v)}
        className="inline-flex min-h-11 items-center gap-1 text-xs font-bold uppercase tracking-widest text-secondary hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
      >
        From {quotes.length} {quotes.length === 1 ? "message" : "messages"}
        <ChevronDown className={cn("h-4 w-4 transition-transform", open && "rotate-180")} aria-hidden="true" />
      </button>
      {open && (
        <ul
          id={id}
          aria-label={conversation ? "Where this comes from, with the conversation around it" : "Where this comes from"}
          className="mt-2 space-y-2"
        >
          {shown.map((q) => (
            <li
              key={q.id}
              className={cn(
                "rounded-2xl px-4 py-3 text-sm",
                q.cited ? "bg-muted/60" : "border border-border/60 text-muted-foreground",
                conversation && q.from_me && "ml-6",
                conversation && !q.from_me && "mr-6",
              )}
            >
              <span className="block text-xs font-semibold text-muted-foreground">
                {q.from_me ? "You" : name} · {conversation ? shortTime(q.sent_at) : shortDate(q.sent_at)}
                {conversation && q.cited && <span className="sr-only"> (this is what it comes from)</span>}
              </span>
              {q.text === null ? (
                <span className="block italic">A message Diadi doesn&apos;t repeat here</span>
              ) : (
                <span className="block whitespace-pre-line [overflow-wrap:anywhere]">&ldquo;{q.text}&rdquo;</span>
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

/**
 * Where someone may not be safe: the messages that raised it, with what was
 * said around them, so you can judge for yourself. Whole and as written, also
 * about health, which Diadi repeats nowhere else. Folded, since this page may be
 * open where someone else can see it.
 */
export function RaisedBy({ partner }: { partner: Pick<PartnerDetail, "id" | "name" | "source"> }) {
  const analysis = usePartnerAnalysis(partner).data;
  if (analysis?.status !== "ready" || !analysis.safety) return null;
  const cites = analysis.raised_by ?? [];
  if (cites.length === 0) {
    return (
      <p className="text-sm text-muted-foreground" data-testid="raised-by-unknown">
        {analysis.updating
          ? "Diadi is looking for the messages that raised this…"
          : "Diadi can't say which messages raised this. To judge for yourself, look back through the chat."}
      </p>
    );
  }
  return (
    <div data-testid="raised-by">
      <Sources
        point={{ cites, around: analysis.raised_around }}
        analysis={{ quotes: analysis.raised_quotes ?? {} }}
        name={partner.name}
      />
    </div>
  );
}

/** The line every read carries: who sees it. */
export function OnlyYou({ analysis }: { analysis?: ChatAnalysis }) {
  return (
    <p className="flex items-start gap-1.5 text-xs text-muted-foreground">
      <Lock className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
      <span>
        Only you see this.
        {analysis && !analysis.current && " Newer messages will be read soon."}
      </span>
    </p>
  );
}

/** Where the read stands, when there isn't one to show. Null when nothing to say. */
export function AnalysisState({ partner, analysis }: { partner: PartnerDetail; analysis?: ChatAnalysis }) {
  const queryClient = useQueryClient();
  const again = useMutation({
    mutationFn: () => readPartnerChatAgain(partner.id),
    onSuccess: (data) => queryClient.setQueryData(["analysis", partner.id], data),
  });
  if (!analysis) return null;
  if (analysis.status === "reading") {
    return (
      <p role="status" className="text-sm text-muted-foreground">
        Diadi is reading your chat with {partner.name}…
      </p>
    );
  }
  if (analysis.status === "failed") {
    return (
      <div role="status" className="flex flex-wrap items-center gap-3 text-sm text-muted-foreground">
        <span>Diadi couldn&apos;t read your chat with {partner.name} just now.</span>
        <button
          type="button"
          onClick={() => again.mutate()}
          disabled={again.isPending}
          className="inline-flex min-h-11 items-center gap-1 font-bold text-secondary hover:underline"
        >
          <RefreshCw className="h-4 w-4" aria-hidden="true" />
          Try again
        </button>
        {again.error && <span role="alert">{parseError(again.error).message}</span>}
      </div>
    );
  }
  if (analysis.uncovered && !analysis.safety) {
    return (
      <p className="text-sm text-muted-foreground" data-testid="uncovered">
        Most of your chat with {partner.name} is in a language Diadi can&apos;t check yet, so it
        gives no status, insight or next steps. It can check English, Spanish, Portuguese,
        French, German, Italian and Dutch.
      </p>
    );
  }
  if (analysis.early && !analysis.safety) {
    return (
      <p className="text-sm text-muted-foreground" data-testid="too-early">
        It&apos;s too early to say more about you and {partner.name}. Diadi needs at least 12
        messages on 3 different days, so bringing in more of your chat would help.
      </p>
    );
  }
  return null;
}

/**
 * The design's "AI Insight" card, from the read: one thing to notice, where
 * it comes from, and what to do about it (`children`), unless the page already
 * leads with something to do.
 */
export function AnalysisInsightCard({
  partner,
  analysis,
  children,
  onNotRight,
}: {
  partner: PartnerDetail;
  analysis: ChatAnalysis;
  children?: React.ReactNode;
  onNotRight: (away: Away) => void;
}) {
  const queryClient = useQueryClient();
  const hide = useMutation({
    mutationFn: (away: Away) => hideKeepInMind(partner.id, away.id),
    onSuccess: (_, away) => {
      onNotRight(away);
      return refreshStatuses(queryClient);
    },
  });
  const insight = analysis.insight;
  if (!insight?.text) return null;
  return (
    <section
      aria-label="Insight"
      className="relative overflow-hidden rounded-[2rem] border border-primary/15 bg-card p-6 shadow-[0_8px_30px_rgba(0,0,0,0.06)]"
    >
      <p className="flex items-center gap-2 text-xs font-bold uppercase tracking-widest text-primary">
        <Lightbulb className="h-4 w-4" aria-hidden="true" />
        Insight
      </p>
      <p className="mt-3 font-serif text-xl font-semibold leading-snug">{insight.text}</p>
      <Sources point={insight} analysis={analysis} name={partner.name} className="mt-2" />
      {insight.id && !analysis.safety && (
        <div>
          <button
            type="button"
            disabled={hide.isPending}
            onClick={() => hide.mutate({ id: insight.id!, words: insight.text! })}
            className={NOT_RIGHT_BUTTON}
          >
            This doesn&apos;t look right
          </button>
          {hide.error && (
            <p role="alert" className="text-sm text-destructive">
              {parseError(hide.error).message}
            </p>
          )}
        </div>
      )}
      {children && <div className="mt-5">{children}</div>}
      <div className="mt-4">
        <OnlyYou analysis={analysis} />
      </div>
    </section>
  );
}

/** Says which insight was just taken away, and takes it back. */
export function UndoInsight({
  partnerId,
  gone,
  onDone,
}: {
  partnerId: string;
  gone: Away;
  onDone: () => void;
}) {
  const queryClient = useQueryClient();
  const undo = useMutation({
    mutationFn: () => unhideKeepInMind(partnerId, gone.id),
    onSuccess: async () => {
      await refreshStatuses(queryClient);
      onDone();
    },
  });
  return (
    <div role="status" className="flex flex-wrap items-center gap-x-4 rounded-2xl bg-muted/70 px-4 text-sm">
      <p className="min-w-0 flex-1 basis-48 py-2.5 [overflow-wrap:anywhere]">
        Taken away: {gone.words}
      </p>
      <button type="button" disabled={undo.isPending} onClick={() => undo.mutate()} className={NOT_RIGHT_BUTTON}>
        Undo
      </button>
      {undo.error && <p className="basis-full pb-2.5 text-destructive">{parseError(undo.error).message}</p>}
    </div>
  );
}
