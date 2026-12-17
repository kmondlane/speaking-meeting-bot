"use client";

import * as React from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowRight, ChevronDown, Lightbulb, Lock, RefreshCw } from "lucide-react";
import { cn } from "@/lib/utils";
import { getPartnerAnalysis, parseError, readPartnerChatAgain } from "@/lib/api";
import type { ChatAnalysis, CitedMessage, PartnerDetail } from "@/lib/api/types";

/**
 * What Diadi makes of your chat with someone: only the person who brought the
 * chat in ever sees it. Every point opens onto the messages it comes from.
 */

/** Read by the talk wizard: a goal to start with, kept off the URL. */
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
      // Private browsing without storage: the wizard just starts without it.
    }
    router.push(`/talks/new?partner=${encodeURIComponent(partnerId)}`);
  };
}

function shortDate(iso: string): string {
  return new Date(iso).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
}

/** "From 2 messages", opening onto those messages. */
export function Sources({
  point,
  analysis,
  name,
  className,
}: {
  point: { cites: string[] };
  analysis: { quotes: Record<string, CitedMessage> };
  name: string;
  className?: string;
}) {
  const [open, setOpen] = React.useState(false);
  const id = React.useId();
  const quotes = point.cites.flatMap((c) => {
    const quote = analysis.quotes[c];
    return quote ? [{ id: c, ...quote }] : [];
  });
  if (quotes.length === 0) return null;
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
        <ul id={id} aria-label="Where this comes from" className="mt-2 space-y-2">
          {quotes.map((q) => (
            <li key={q.id} className="rounded-2xl bg-muted/60 px-4 py-3 text-sm">
              <span className="block text-xs font-semibold text-muted-foreground">
                {q.from_me ? "You" : name} · {shortDate(q.sent_at)}
              </span>
              <span className="block">&ldquo;{q.text}&rdquo;</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

/** The line every read carries: who sees it, and what it was made from. */
export function OnlyYou({ name, analysis }: { name: string; analysis?: ChatAnalysis }) {
  return (
    <p className="flex items-start gap-1.5 text-xs text-muted-foreground">
      <Lock className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
      <span>
        Only you see this. Diadi read{" "}
        {analysis?.messages_read
          ? `your last ${analysis.messages_read.toLocaleString()} WhatsApp messages`
          : "your WhatsApp messages"}{" "}
        with {name} to write it.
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
  return null;
}

/**
 * The design's "AI Insight" card, from the read: one thing to notice, where
 * it comes from, and a talk with the goal it suggests.
 */
export function AnalysisInsightCard({ partner, analysis }: { partner: PartnerDetail; analysis: ChatAnalysis }) {
  const start = useStartTalkWithGoal(partner.id);
  const insight = analysis.insight;
  if (!insight?.text) return null;
  const firstName = partner.name.trim().split(/\s+/)[0] || partner.name;
  const goal = analysis.proposed_goal?.goal ?? analysis.next_steps[0]?.goal ?? null;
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
      {goal && (
        <p className="mt-3 text-sm text-muted-foreground">
          A goal to start from: <span className="font-semibold text-foreground">{goal}</span>
        </p>
      )}
      <button
        type="button"
        onClick={() => start(goal)}
        className="mt-5 flex min-h-12 w-full items-center justify-between rounded-full bg-foreground px-6 text-base font-bold text-background transition-transform hover:scale-[1.01] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2"
      >
        Start talk with {firstName}
        <ArrowRight className="h-5 w-5" aria-hidden="true" />
      </button>
      <div className="mt-4">
        <OnlyYou name={partner.name} analysis={analysis} />
      </div>
    </section>
  );
}

/** Links to the growth path and the journey, under the insight. */
export function AnalysisLinks({ partner, analysis }: { partner: PartnerDetail; analysis?: ChatAnalysis }) {
  const hasPath = analysis?.status === "ready" && (analysis.focus || analysis.next_steps.length > 0 || analysis.summary);
  const rows = [
    hasPath && {
      href: `/partners/${partner.id}/growth`,
      title: "Growth path",
      line: "A focus, next steps and a goal, from your messages",
    },
    {
      href: `/partners/${partner.id}/journey`,
      title: "Journey",
      line: "How things have stood after each talk, and the moments that mattered",
    },
  ].filter(Boolean) as { href: string; title: string; line: string }[];
  return (
    <ul className="space-y-3">
      {rows.map((row) => (
        <li key={row.href}>
          <Link
            href={row.href}
            className="flex items-center justify-between gap-3 rounded-[1.5rem] border border-border/50 bg-card p-4 transition-colors hover:bg-muted/40 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          >
            <span>
              <span className="block font-semibold">{row.title}</span>
              <span className="block text-sm text-muted-foreground">{row.line}</span>
            </span>
            <ArrowRight className="h-4 w-4 shrink-0" aria-hidden="true" />
          </Link>
        </li>
      ))}
    </ul>
  );
}
