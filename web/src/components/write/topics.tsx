"use client";

import { Check, PenLine, Phone, Plus } from "lucide-react";
import { Sources } from "@/components/partners/analysis";
import { ReplyQuote, replyTarget, type ReplyTarget } from "@/components/write/reply";
import { OUTLINE_ACTION, SOFT_ACTION } from "@/components/write/styles";
import { Dismiss, callWarranted, firstNameOf, suggestionAction } from "@/components/write/suggestions";
import type {
  ChatAnalysis,
  CitedMessage,
  MessageSuggestion,
  SuggestionKind,
  WriteIdea,
  WriteIdeas,
} from "@/lib/api/types";
import { cn } from "@/lib/utils";

/** Something to say to this person, found in your chat: what a read of it
 * suggests, or a thing you could bring up. */
export interface Topic {
  id: string;
  kind: SuggestionKind;
  label: string;
  why: string;
  /** A first line for it. */
  line: string;
  cites: string[];
  around?: string[];
  replyTo: ReplyTarget | null;
  quotes: Record<string, CitedMessage>;
  suggestion?: MessageSuggestion;
  /** The idea in it, when the read and the ideas found the same thing. */
  ideaId?: string;
}

/** One that is on. `inBox`: its first line was put in the message box. */
export interface TopicOn {
  topic: Topic;
  inBox: boolean;
}

/** One to mend, or to ask to talk: it gets a message of its own. The server
 * holds to it too (core/message_drafts.py, _together). */
const standsAlone = (topic: Topic) => callWarranted(topic.kind);

/** Whether an idea is the same thing as a suggestion: one rests on nothing the
 * other doesn't. It names it better ("The lake" for "Reply to Dana"). */
function sameThing(suggestion: MessageSuggestion, idea: WriteIdea): boolean {
  const within = (some: string[], all: string[]) => some.length > 0 && some.every((id) => all.includes(id));
  return (
    callWarranted(suggestion.kind) === callWarranted(idea.kind) &&
    (within(idea.cites, suggestion.cites) || within(suggestion.cites, idea.cites))
  );
}

/** All there is to bring up, what the read suggests first, none twice. */
export function topicsFrom(
  name: string,
  analysis: ChatAnalysis | undefined,
  ideas: WriteIdeas | undefined,
): Topic[] {
  const left: WriteIdea[] = ideas?.status === "ready" ? [...ideas.ideas] : [];
  const ideaQuotes = ideas?.quotes ?? {};
  const topics: Topic[] = (analysis?.suggestions ?? []).map((suggestion) => {
    const at = left.findIndex((idea) => sameThing(suggestion, idea));
    const same = at >= 0 ? left.splice(at, 1)[0] : undefined;
    const quotes = { ...ideaQuotes, ...analysis?.quotes };
    return {
      id: suggestion.id,
      kind: suggestion.kind,
      label: same?.title ?? suggestionAction(suggestion.kind, name),
      why: suggestion.reason,
      line: suggestion.draft,
      cites: suggestion.cites,
      around: suggestion.around,
      replyTo: replyTarget(suggestion.reply_to, quotes),
      quotes,
      suggestion,
      ideaId: same?.id,
    };
  });
  return [
    ...topics,
    ...left.map((idea) => ({
      id: idea.id,
      kind: idea.kind,
      label: idea.title,
      why: idea.why,
      line: idea.opener,
      cites: idea.cites,
      around: idea.around,
      replyTo: replyTarget(idea.reply_to, ideaQuotes),
      quotes: ideaQuotes,
      ideaId: idea.id,
    })),
  ];
}

/** Those on, each as the last read of the chat has it. One it no longer finds
 * stays as it was: the message is still about it. */
export function asFoundNow(on: TopicOn[], topics: Topic[]): TopicOn[] {
  const taken = new Set(on.map((one) => one.topic.id));
  return on.map((one) => {
    if (topics.some((topic) => topic.id === one.topic.id)) return one;
    const anew = topics.find(
      (topic) =>
        !taken.has(topic.id) &&
        topic.kind === one.topic.kind &&
        topic.cites.some((id) => one.topic.cites.includes(id)),
    );
    if (!anew) return one;
    taken.add(anew.id);
    return { ...one, topic: anew };
  });
}

/** Those on after a press on `topic`. A hard subject and the rest take turns. */
export function toggled(on: TopicOn[], topic: Topic): TopicOn[] {
  if (on.some((one) => one.topic.id === topic.id)) return on.filter((one) => one.topic.id !== topic.id);
  const next = { topic, inBox: false };
  return standsAlone(topic) || on.some((one) => standsAlone(one.topic)) ? [next] : [...on, next];
}

/** WhatsApp quotes one message: theirs, when it's the only one the topics answer. */
export function quoteFor(on: TopicOn[]): ReplyTarget | null {
  const answered = on.flatMap(({ topic }) => (topic.replyTo ? [topic.replyTo] : []));
  return answered.every((to) => to.message_id === answered[0]?.message_id) ? (answered[0] ?? null) : null;
}

/** What to bring up: each switched on or off, and the messages behind those
 * that are on. Nothing here changes what you wrote. */
export function Topics({
  partner,
  topics,
  on,
  loading,
  onToggle,
  onStart,
  onDismissed,
  onCall,
}: {
  partner: { id: string; name: string };
  topics: Topic[];
  on: TopicOn[];
  loading: boolean;
  onToggle: (topic: Topic) => void;
  /** Puts its first line in the box. Left out once there is something there. */
  onStart?: (topic: Topic) => void;
  onDismissed: (topic: Topic) => void;
  onCall: (goal?: string | null) => void;
}) {
  // One a newer read no longer finds stays while it is on.
  const gone = on.map((one) => one.topic).filter((topic) => !topics.some((t) => t.id === topic.id));
  const all = [...topics, ...gone];
  if (all.length === 0 && !loading) return null;
  const shown = all.filter((topic) => on.some((one) => one.topic.id === topic.id));
  return (
    <div data-testid="topics">
      <h3 id="topics-title" className="font-sans text-sm font-semibold text-muted-foreground">
        Topics
      </h3>
      <div role="group" aria-labelledby="topics-title" className="mt-2 flex flex-wrap gap-2">
        {all.map((topic) => {
          const isOn = shown.includes(topic);
          const Icon = isOn ? Check : Plus;
          return (
            <button
              key={topic.id}
              type="button"
              aria-pressed={isOn}
              onClick={() => onToggle(topic)}
              data-testid="topic"
              className={cn(
                "inline-flex min-h-11 max-w-full items-center gap-1.5 rounded-3xl border px-3.5 py-2 text-left text-sm font-semibold leading-tight transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2",
                isOn
                  ? "border-secondary bg-secondary text-secondary-foreground"
                  : "border-border bg-card hover:bg-muted",
              )}
            >
              <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
              <span className="min-w-0 [overflow-wrap:anywhere]">{topic.label}</span>
            </button>
          );
        })}
        {loading && (
          <p role="status" className="flex min-h-11 items-center gap-2 text-sm text-muted-foreground">
            <span aria-hidden="true" className="h-2 w-2 animate-pulse rounded-full bg-primary motion-reduce:animate-none" />
            Diadi is looking for things you could say to {firstNameOf(partner.name)}…
          </p>
        )}
      </div>
      {shown.length > 0 && (
        <ul aria-label="Switched on" className="mt-3 divide-y divide-border/60 rounded-2xl bg-primary/5 px-4 py-1">
          {shown.map((topic) => (
            <li key={topic.id} data-testid="topic-on" className="py-3">
              <p className="text-sm leading-relaxed">
                {shown.length > 1 && <span className="font-semibold">{topic.label}: </span>}
                {topic.why}
              </p>
              {onStart && shown.length === 1 && (
                <blockquote className="mt-2 rounded-2xl rounded-tl-md bg-card px-4 py-3 font-serif text-base leading-snug">
                  {topic.replyTo && <ReplyQuote to={topic.replyTo} name={partner.name} className="mb-2" />}
                  {topic.line}
                </blockquote>
              )}
              <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1">
                {onStart && shown.length === 1 && (
                  <button type="button" onClick={() => onStart(topic)} className={cn(SOFT_ACTION, "my-1")}>
                    <PenLine className="h-4 w-4" aria-hidden="true" />
                    Start from this
                  </button>
                )}
                {callWarranted(topic.kind) && (
                  <button
                    type="button"
                    onClick={() => onCall(topic.suggestion?.goal ?? null)}
                    className={cn(OUTLINE_ACTION, "my-1")}
                  >
                    <Phone className="h-4 w-4" aria-hidden="true" />
                    Plan the call
                  </button>
                )}
                <Sources point={topic} analysis={topic} name={partner.name} />
                {topic.suggestion && (
                  <Dismiss
                    partnerId={partner.id}
                    suggestion={topic.suggestion}
                    onDismissed={() => onDismissed(topic)}
                  />
                )}
              </div>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
