"use client";

import * as React from "react";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { CalendarDays, ChevronDown, Lock, PenLine, Target } from "lucide-react";
import { cn } from "@/lib/utils";
import { HealthBadge, HealthReasons, canDispute } from "@/components/partners";
import { Sources } from "@/components/partners/analysis";
import { KindTag, firstNameOf } from "@/components/write/suggestions";
import { ReplyQuote, replyTarget, type ReplyTarget } from "@/components/write/reply";
import { SOFT_ACTION, TEXT_ACTION } from "@/components/write/styles";
import { getWriteContext, getWriteIdeas, listPartnerNotes } from "@/lib/api";
import type {
  ChatAnalysis,
  ComingUpItem,
  PartnerDetail,
  WriteContext,
  WriteIdea,
  WriteIdeas,
} from "@/lib/api/types";

/** What the panel and the ideas are fetched under, so new messages refresh them
 * (hooks/use-people-changes.ts). */
export const WRITE_CONTEXT_KEY = "write-context";
export const WRITE_IDEAS_KEY = "write-ideas";

export function useWriteContext(partnerId: string) {
  return useQuery({
    queryKey: [WRITE_CONTEXT_KEY, partnerId],
    queryFn: () => getWriteContext(partnerId),
    retry: false,
  });
}

/** Things to say. Made by the model, so asked for once and kept while the page
 * is open; the server makes them again only when the chat changed. */
export function useWriteIdeas(partnerId: string, enabled: boolean) {
  return useQuery({
    queryKey: [WRITE_IDEAS_KEY, partnerId],
    queryFn: () => getWriteIdeas(partnerId),
    enabled,
    retry: false,
    staleTime: 10 * 60_000,
    refetchOnWindowFocus: false,
  });
}

function day(iso: string): string {
  return new Date(iso).toLocaleDateString(undefined, { day: "numeric", month: "short" });
}

function dayOf(date: string): string {
  // A YYYY-MM-DD is a day in the reader's own calendar, not a moment in UTC.
  const [y, m, d] = date.split("-").map(Number);
  return new Date(y ?? 1970, (m ?? 1) - 1, d ?? 1).toLocaleDateString(undefined, {
    day: "numeric",
    month: "short",
  });
}

// ---------------------------------------------------------------------------
// Things you could say
// ---------------------------------------------------------------------------

/** A few things to bring up, from the chat, each with a first line in your own
 * words there and the messages it comes from. Says nothing where there is
 * nothing to say: the suggestions' own states explain a muted or at-risk chat. */
export function WriteIdeasList({
  partner,
  ideas,
  loading,
  onUse,
}: {
  partner: PartnerDetail;
  ideas?: WriteIdeas;
  loading: boolean;
  onUse: (opener: string, idea: WriteIdea, replyTo: ReplyTarget | null) => void;
}) {
  const first = firstNameOf(partner.name);
  if (loading) {
    return (
      <p role="status" className="flex items-center gap-2 text-sm text-muted-foreground">
        <span aria-hidden="true" className="h-2 w-2 animate-pulse rounded-full bg-primary motion-reduce:animate-none" />
        Diadi is looking for things you could say to {first}…
      </p>
    );
  }
  if (!ideas || ideas.status !== "ready" || ideas.ideas.length === 0) return null;
  return (
    <div className="space-y-3" data-testid="write-ideas">
      <h3 className="font-sans text-sm font-semibold text-muted-foreground">Things you could say</h3>
      <ul aria-label="Things you could say" className="space-y-3">
        {ideas.ideas.map((idea) => {
          const replyTo = replyTarget(idea.reply_to, ideas.quotes);
          return (
            <li key={idea.id} data-testid="write-idea" className="rounded-2xl border border-border/60 p-4">
              <div className="flex flex-wrap items-center gap-2">
                <KindTag kind={idea.kind} />
                <h4 className="font-serif text-lg font-semibold">{idea.title}</h4>
              </div>
              <p className="mt-1 text-sm leading-relaxed">{idea.why}</p>
              <Sources point={idea} analysis={ideas} name={partner.name} />
              <blockquote className="mt-2 rounded-2xl rounded-tl-md bg-muted/60 px-4 py-3 font-serif text-base leading-snug">
                {replyTo && <ReplyQuote to={replyTo} name={partner.name} className="mb-2" />}
                {idea.opener}
              </blockquote>
              <button type="button" onClick={() => onUse(idea.opener, idea, replyTo)} className={cn(SOFT_ACTION, "mt-3")}>
                <PenLine className="h-4 w-4" aria-hidden="true" />
                Start from this
              </button>
            </li>
          );
        })}
      </ul>
      {ideas.heated && (
        <p className="text-xs text-muted-foreground">
          Your last messages are tense, so these only mend things or ask for a time to talk.
        </p>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Beside the message
// ---------------------------------------------------------------------------

function Section({
  title,
  icon,
  children,
  testId,
}: {
  title: string;
  icon?: React.ReactNode;
  children: React.ReactNode;
  testId?: string;
}) {
  return (
    <section data-testid={testId} className="border-t border-border/60 pt-4 first:border-t-0 first:pt-0">
      <h3 className="section-header flex items-center gap-1.5 font-bold">
        {icon}
        {title}
      </h3>
      <div className="mt-2">{children}</div>
    </section>
  );
}

function comingUpLine(item: ComingUpItem, first: string): string | null {
  switch (item.type) {
    case "date":
      return item.date ? `${item.title}: ${dayOf(item.date)}${item.yearly ? ", every year" : ""}` : null;
    case "call":
      return item.at ? `A call about “${item.title}”, ${day(item.at)}` : `A call about “${item.title}”`;
    case "drifting":
      return item.last_at
        ? `Quieter than usual: last in touch ${day(item.last_at)}, when you're usually in touch every ${Math.round(item.usual_days ?? 0)} days.`
        : "Quieter than usual for you two.";
    case "unsettled":
      return null; // "How things stand" says it.
    case "safety":
      return null; // Only Home has this one, and nothing is suggested here.
    case "insight":
      return item.title ? `New: ${item.title}` : null;
    case "open_thread":
      if (item.kind === "request") return `${first} asked for a call about “${item.title}”`;
      if (item.kind === "goal") return `Your goal, no call yet: “${item.title}”`;
      return null; // An unanswered message is under "Waiting for you".
  }
}

/** The status and its reason, the last messages, what's waiting, what's coming
 * up, what to keep in mind and your open goals with this person. Only you see
 * any of it. Where someone may be at risk there is no status and nothing is
 * recommended. */
export function WriteContextPanel({
  partner,
  analysis,
  context,
  loading,
  onAbout,
}: {
  partner: PartnerDetail;
  analysis?: ChatAnalysis;
  context?: WriteContext;
  loading: boolean;
  onAbout: (about: string) => void;
}) {
  const first = firstNameOf(partner.name);
  const [why, setWhy] = React.useState(false);
  const notes = useQuery({
    queryKey: ["partner-notes", partner.id],
    queryFn: () => listPartnerNotes(partner.id),
    retry: false,
  });
  const health = partner.health;
  const ready = analysis?.status === "ready" ? analysis : undefined;
  const atRisk = Boolean(context?.at_risk || ready?.safety || health.status === "not_shown");

  const waitingMessage = atRisk
    ? undefined
    : context?.coming_up.find((i) => i.type === "open_thread" && i.kind === "message");
  const open = atRisk ? [] : (ready?.getting_on ?? []).filter((p) => p.kind === "open");
  const coming = atRisk
    ? []
    : (context?.coming_up ?? [])
        .map((item) => ({ item, line: comingUpLine(item, first) }))
        .filter((x): x is { item: ComingUpItem; line: string } => Boolean(x.line));
  const keep = ready?.keep_in_mind ?? [];
  const ownNotes = notes.data?.notes ?? [];
  const goals = context?.goals ?? [];
  const messages = context?.messages ?? [];

  return (
    <aside
      aria-labelledby="write-context-title"
      className="space-y-4 rounded-[2rem] bg-card p-5 shadow-card sm:p-6"
      data-testid="write-context"
    >
      <h2 id="write-context-title" className="font-serif text-xl font-semibold">
        With {first}
      </h2>

      <Section title="How things stand" testId="write-status">
        <HealthBadge health={health} />
        {health.reason && !atRisk && <p className="mt-2 text-sm leading-relaxed">{health.reason}</p>}
        {!atRisk && (health.reasons.length > 0 || Boolean(health.set_aside?.length)) && (
          <>
            <button
              type="button"
              aria-expanded={why}
              onClick={() => setWhy((v) => !v)}
              className="mt-1 inline-flex min-h-11 items-center gap-1 text-xs font-bold uppercase tracking-widest text-secondary hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
            >
              Why
              <ChevronDown className={cn("h-4 w-4 transition-transform", why && "rotate-180")} aria-hidden="true" />
            </button>
            {why && (
              <HealthReasons
                reasons={health.reasons}
                quotes={health.quotes}
                name={first}
                partnerId={canDispute(health) ? partner.id : undefined}
                setAside={health.set_aside}
              />
            )}
          </>
        )}
      </Section>

      {loading && (
        <div aria-busy="true" className="space-y-2 border-t border-border/60 pt-4">
          {[0, 1, 2].map((i) => (
            <div key={i} className="h-12 animate-pulse rounded-2xl bg-muted/60 motion-reduce:animate-none" />
          ))}
        </div>
      )}

      {messages.length > 0 && (
        <Section title="Last messages" testId="write-latest">
          <ol className="space-y-2">
            {messages.map((m) => (
              <li
                key={m.message_id}
                className={cn(
                  "rounded-2xl px-3 py-2 text-sm",
                  m.from_me ? "ml-6 bg-primary/5" : "mr-6 bg-muted/60",
                )}
              >
                <span className="block text-xs font-semibold text-muted-foreground">
                  {m.from_me ? "You" : first} · {day(m.sent_at)}
                </span>
                {m.text ?? <span className="italic text-muted-foreground">A message Diadi doesn&apos;t repeat here</span>}
              </li>
            ))}
          </ol>
        </Section>
      )}

      {(waitingMessage || open.length > 0) && ready && (
        <Section title="Waiting for you" testId="write-waiting">
          <ul className="space-y-2 text-sm">
            {waitingMessage && (
              <li>
                {waitingMessage.title
                  ? <>{first}&apos;s last message hasn&apos;t had an answer: <q>{waitingMessage.title}</q></>
                  : `${first}'s last message hasn't had an answer.`}
              </li>
            )}
            {open.map((point) => (
              <li key={point.id}>
                <span>{point.text}</span>
                <Sources point={point} analysis={ready} name={partner.name} />
              </li>
            ))}
          </ul>
        </Section>
      )}

      {coming.length > 0 && (
        <Section title="Coming up" icon={<CalendarDays className="h-3.5 w-3.5" aria-hidden="true" />} testId="write-coming-up">
          <ul className="space-y-1.5 text-sm">
            {coming.map(({ item, line }) => (
              <li key={item.id}>{line}</li>
            ))}
          </ul>
        </Section>
      )}

      {(keep.length > 0 || ownNotes.length > 0) && (
        <Section title="Keep in mind" testId="write-keep">
          <ul className="space-y-2 text-sm">
            {keep.map((point) => (
              <li key={point.id}>
                {point.text}
                {ready && <Sources point={point} analysis={ready} name={partner.name} />}
              </li>
            ))}
            {ownNotes.map((note) => (
              <li key={note.id} className="flex items-start gap-1.5">
                <Lock className="mt-0.5 h-3.5 w-3.5 shrink-0 text-muted-foreground" aria-label="Your note" />
                <span>
                  {note.text}
                  {note.url && (
                    <a href={note.url} target="_blank" rel="noopener noreferrer" className="ml-1 rounded-sm text-secondary underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">
                      link
                    </a>
                  )}
                </span>
              </li>
            ))}
          </ul>
        </Section>
      )}

      {goals.length > 0 && (
        <Section title="Your goals with them" icon={<Target className="h-3.5 w-3.5" aria-hidden="true" />} testId="write-goals">
          <ul className="space-y-2 text-sm">
            {goals.map((goal) => (
              <li key={goal.id} className="flex flex-wrap items-center gap-x-2">
                <Link href={goal.open_path} className={cn(TEXT_ACTION, "text-foreground")}>
                  {goal.goal}
                </Link>
                <button
                  type="button"
                  onClick={() => onAbout(goal.goal)}
                  className={cn(TEXT_ACTION, "text-xs")}
                >
                  Write about this
                </button>
              </li>
            ))}
          </ul>
        </Section>
      )}

      <p className="flex items-start gap-1.5 text-xs text-muted-foreground">
        <Lock className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
        Only you see this. {first} never does.
      </p>
    </aside>
  );
}
