"use client";

import * as React from "react";
import Link from "next/link";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ArrowRight, Lock, PenLine, Phone, X } from "lucide-react";
import { cn } from "@/lib/utils";
import { markSuggestion, muteSuggestions, parseError } from "@/lib/api";
import type {
  ChatAnalysis,
  DismissWhy,
  MessageSuggestion,
  PartnerDetail,
  SuggestionKind,
} from "@/lib/api/types";
import { Sources, useStartTalkWithGoal } from "@/components/partners/analysis";
import { ReplyQuote, replyTarget } from "@/components/write/reply";

/**
 * Messages Diadi suggests you send next, from your chat with someone. Only
 * you see them, and Diadi never sends one: you copy it and send it from your
 * own WhatsApp. Helping one person show up better is allowed since
 * 2026-12-18 (docs/DIADI_PRD.md, section 2).
 */

export function firstNameOf(name: string): string {
  return name.trim().split(/\s+/)[0] || name;
}

/** What the suggestion asks you to do, as a button or heading would say it. */
export function suggestionAction(kind: SuggestionKind, name: string): string {
  const first = firstNameOf(name);
  switch (kind) {
    case "reply":
      return `Reply to ${first}`;
    case "thanks":
      return `Say thanks to ${first}`;
    case "follow_through":
      return `Tell ${first} where it stands`;
    case "reach_out":
      return `Say hello to ${first}`;
    case "repair":
      return `Mend things with ${first}`;
    case "ask_talk":
      return `Ask ${first} to talk`;
  }
}

/**
 * The suggestions a call is warranted for: an argument to mend, or something
 * open that the suggestion itself asks to talk about. For the rest a message
 * is enough, and no call is put next to it.
 */
export function callWarranted(kind: SuggestionKind): boolean {
  return kind === "repair" || kind === "ask_talk";
}

const KIND_WORDS: Record<SuggestionKind, string> = {
  reply: "Reply",
  thanks: "Thanks",
  follow_through: "Follow through",
  reach_out: "Reach out",
  repair: "Mend",
  ask_talk: "Ask to talk",
};

export function KindTag({ kind, className }: { kind: SuggestionKind; className?: string }) {
  return (
    <span
      className={cn(
        "inline-flex items-center rounded-full bg-primary/10 px-2.5 py-0.5 text-xs font-semibold text-secondary",
        className,
      )}
    >
      {KIND_WORDS[kind]}
    </span>
  );
}

export function writePath(partnerId: string, suggestionId?: string): string {
  const query = new URLSearchParams({ partner: partnerId });
  if (suggestionId) query.set("s", suggestionId);
  return `/write?${query.toString()}`;
}

/** Read by Write: what the message is about, kept off the URL. */
export const WRITE_ABOUT_KEY = (partnerId: string) => `diadi-write-about:${partnerId}`;

/** The line every suggestion carries: who sees it, and who sends. */
export function YouSend({ name, className }: { name: string; className?: string }) {
  return (
    <p className={cn("flex items-start gap-1.5 text-xs text-muted-foreground", className)}>
      <Lock className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
      <span>
        Only you see this. Diadi never sends anything to {firstNameOf(name)}: you send it yourself,
        from your own WhatsApp.
      </span>
    </p>
  );
}

const WHYS: { why: DismissWhy; label: string }[] = [
  { why: "wrong", label: "It's wrong" },
  { why: "not_now", label: "Not now" },
  { why: "not_diadis_business", label: "Not Diadi's business" },
];

/** Put a suggestion away, with why in one tap. */
export function Dismiss({
  partnerId,
  suggestion,
  onDismissed,
}: {
  partnerId: string;
  suggestion: MessageSuggestion;
  onDismissed?: () => void;
}) {
  const queryClient = useQueryClient();
  const [asking, setAsking] = React.useState(false);
  const dismiss = useMutation({
    mutationFn: (why: DismissWhy) =>
      markSuggestion(partnerId, suggestion.id, { action: "dismissed", why, kind: suggestion.kind }),
    onSuccess: () => {
      onDismissed?.();
      queryClient.invalidateQueries({ queryKey: ["analysis", partnerId] });
      queryClient.invalidateQueries({ queryKey: ["chat-glances"] });
    },
  });
  if (!asking) {
    return (
      <button
        type="button"
        onClick={() => setAsking(true)}
        className="inline-flex min-h-11 items-center gap-1 px-2 text-sm font-semibold text-muted-foreground hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
      >
        <X className="h-4 w-4" aria-hidden="true" />
        Not this
      </button>
    );
  }
  return (
    <div role="group" aria-label="Why not?" className="flex w-full flex-wrap items-center gap-2">
      <span className="text-sm text-muted-foreground">Why not?</span>
      {WHYS.map(({ why, label }) => (
        <button
          key={why}
          type="button"
          disabled={dismiss.isPending}
          onClick={() => dismiss.mutate(why)}
          className="inline-flex min-h-11 items-center rounded-full border border-border bg-card px-3 text-sm font-semibold hover:bg-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-60"
        >
          {label}
        </button>
      ))}
      {dismiss.isError && (
        <p role="alert" className="w-full text-sm text-destructive">
          {parseError(dismiss.error).message}
        </p>
      )}
    </div>
  );
}

/** When there are no suggestions to show, the reason, if there is one to give. */
export function SuggestionsState({
  partner,
  analysis,
}: {
  partner: Pick<PartnerDetail, "id" | "name">;
  analysis: ChatAnalysis;
}) {
  const queryClient = useQueryClient();
  const first = firstNameOf(partner.name);
  const unmute = useMutation({
    mutationFn: () => muteSuggestions(partner.id, false),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["analysis", partner.id] });
      queryClient.invalidateQueries({ queryKey: ["chat-glances"] });
    },
  });
  if (analysis.status !== "ready" || !analysis.drafts) return null;
  if (analysis.safety) {
    return (
      <p className="rounded-2xl bg-muted/60 px-4 py-3 text-sm" data-testid="suggestions-safety">
        Some of what is in this chat sounds hard, so Diadi doesn&apos;t suggest messages here. If
        you ever feel unsafe with someone, talk to a person you trust or a local support line.
        Diadi is not a crisis service.
      </p>
    );
  }
  if (analysis.muted) {
    return (
      <p className="flex flex-wrap items-center gap-x-3 text-sm text-muted-foreground" data-testid="suggestions-muted">
        You asked Diadi not to suggest messages for {first}.
        <button
          type="button"
          disabled={unmute.isPending}
          onClick={() => unmute.mutate()}
          className="inline-flex min-h-11 items-center font-bold text-secondary hover:underline"
        >
          Suggest again
        </button>
      </p>
    );
  }
  if (analysis.wrote_since) {
    return (
      <p className="text-sm text-muted-foreground" data-testid="suggestions-wrote">
        You&apos;ve written to {first} since Diadi last read your chat, so its suggestions are put
        away. New ones come with the next read.
      </p>
    );
  }
  return null;
}

/**
 * The person's page leads with this: the one best thing to write next, why,
 * where it comes from, and the way to write it. A call is offered beside it
 * only when the suggestion is about something that needs one.
 */
export function NextWith({ partner, analysis }: { partner: PartnerDetail; analysis: ChatAnalysis }) {
  const startTalk = useStartTalkWithGoal(partner.id);
  const suggestion = analysis.suggestions[0];
  if (!suggestion) return null;
  const first = firstNameOf(partner.name);
  const call = callWarranted(suggestion.kind);
  const replyTo = replyTarget(suggestion.reply_to, analysis.quotes);
  const more = analysis.suggestions.length - 1;
  return (
    <section
      aria-labelledby="next-with-title"
      data-testid="next-with"
      className="rounded-[2rem] border border-primary/20 bg-card p-6 shadow-[0_8px_30px_rgba(0,0,0,0.06)]"
    >
      <p className="flex items-center gap-2 text-xs font-bold uppercase tracking-widest text-primary">
        <PenLine className="h-4 w-4" aria-hidden="true" />
        Next with {first}
      </p>
      <h2 id="next-with-title" className="mt-3 font-serif text-xl font-semibold leading-snug">
        {suggestionAction(suggestion.kind, partner.name)}
      </h2>
      <p className="mt-1.5 text-sm leading-relaxed">{suggestion.reason}</p>
      <Sources point={suggestion} analysis={analysis} name={partner.name} className="mt-1" />
      <blockquote className="mt-3 rounded-2xl rounded-tl-md bg-muted/60 px-4 py-3 font-serif text-base leading-snug">
        {replyTo && <ReplyQuote to={replyTo} name={partner.name} className="mb-2" />}
        {suggestion.draft}
      </blockquote>
      <div className="mt-5 flex flex-wrap gap-2 sm:flex-nowrap">
        <Link
          href={writePath(partner.id, suggestion.id)}
          className="inline-flex min-h-12 w-full flex-1 items-center justify-center gap-2 whitespace-nowrap rounded-full bg-foreground px-5 text-base font-bold text-background transition-colors hover:bg-foreground/90 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2"
        >
          <PenLine className="h-4 w-4 shrink-0" aria-hidden="true" />
          Write it
        </Link>
        {call && (
          <button
            type="button"
            onClick={() => startTalk(suggestion.goal ?? null)}
            className="inline-flex min-h-12 w-full flex-1 items-center justify-center gap-2 whitespace-nowrap rounded-full bg-primary/10 px-5 text-base font-bold text-secondary transition-colors hover:bg-primary/20 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2"
          >
            <Phone className="h-4 w-4 shrink-0" aria-hidden="true" />
            Plan a call
          </button>
        )}
      </div>
      {more > 0 && (
        <Link
          href={writePath(partner.id)}
          className="mt-2 inline-flex min-h-11 items-center gap-1 text-sm font-semibold text-secondary hover:underline"
        >
          {more} more {more === 1 ? "suggestion" : "suggestions"}
          <ArrowRight className="h-4 w-4" aria-hidden="true" />
        </Link>
      )}
      <YouSend name={partner.name} className="mt-3" />
    </section>
  );
}
