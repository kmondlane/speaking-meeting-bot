"use client";

import * as React from "react";
import { useMutation } from "@tanstack/react-query";
import { Check, Copy, MessageCircle, Sparkles } from "lucide-react";
import { Textarea } from "@/components/ui/textarea";
import { Sources, useStartTalkWithGoal } from "@/components/partners/analysis";
import { useWriteContext } from "@/components/write/context";
import { Drafts } from "@/components/write/drafts";
import { ReplyQuote, withQuote, type ReplyTarget } from "@/components/write/reply";
import { OUTLINE_ACTION, SOFT_ACTION, TEXT_ACTION } from "@/components/write/styles";
import { firstNameOf } from "@/components/write/suggestions";
import { draftForOccasion } from "@/lib/api";
import type { MessageDrafts, OccasionPerson, OccasionSummary } from "@/lib/api/types";
import { cn } from "@/lib/utils";

const MAX_MESSAGE = 1500;

/**
 * What you've begun writing, kept in this tab: opening WhatsApp can reload the
 * page. Under the holiday, its year and today's first greeting, so nothing
 * written for the day comes back once it is over.
 */
function useKeptText(occasion: OccasionSummary, partnerId: string) {
  const key = `diadi-holiday:${occasion.id}:${occasion.greetings[0]}:${partnerId}`;
  const [text, setText] = React.useState(() => {
    try {
      return window.sessionStorage.getItem(key) ?? "";
    } catch {
      return "";
    }
  });
  const keep = (next: string) => {
    setText(next);
    try {
      if (next) window.sessionStorage.setItem(key, next);
      else window.sessionStorage.removeItem(key);
    } catch {
      // Private browsing without storage: it just isn't kept.
    }
  };
  return [text, keep] as const;
}

/**
 * A greeting with their name, or without one when the name saved isn't one to
 * call them by ("Number ending 4821", "Dr. Patel").
 */
export function greetingTo(greeting: string, name: string): string {
  const first = firstNameOf(name);
  const callable =
    /^[\p{L}\p{M}'’-]+$/u.test(first) &&
    !/^number ending\b/i.test(name.trim()) &&
    !/^(dr|mr|mrs|ms|miss|mx|prof|professor|sir|rev|father|capt|aunt|auntie|uncle|the)$/i.test(first);
  return callable ? `${greeting}, ${first}!` : `${greeting}!`;
}

// Said by opening the message, not by pressing for help with it.
const OPENED = "\u0000";
const firstAsks = new Map<string, Promise<MessageDrafts>>();

/** The first message for someone, asked for once in this tab: opening theirs
 * again, or pressing twice, waits for the same one. One that failed is asked again. */
function askOnce(key: string, ask: () => Promise<MessageDrafts>): Promise<MessageDrafts> {
  const before = firstAsks.get(key);
  if (before) return before;
  const forget = () => firstAsks.delete(key);
  const made = ask();
  firstAsks.set(key, made);
  made.then((result) => result.status !== "ready" && forget(), forget);
  return made;
}

interface Filled {
  text: string;
  draft: MessageDrafts["drafts"][number];
  quotes: MessageDrafts["quotes"];
}

/** The greeting a message opens with, of those to choose from. */
function openingOf(text: string, greetings: string[]): string | undefined {
  const start = text.toLowerCase();
  return greetings.find((greeting) => start.startsWith(greeting.toLowerCase()));
}

/** Another greeting on the same message: the words after it stay. */
function withGreeting(text: string, greeting: string, occasion: OccasionSummary, name: string) {
  const now = openingOf(text, occasion.greetings);
  if (now) return greeting + text.slice(now.length);
  return `${greetingTo(greeting, name)}${text.trim() && ` ${text.trimStart()}`}`;
}

/**
 * A message to one person, on the holiday's page. Opening it asks Diadi for one
 * from your chat with them (core/holiday_messages.py), over a plain greeting
 * that is there from the start and stays when there is nothing to go on. You
 * choose the greeting, change the words, and send it from your own WhatsApp.
 */
export function HolidayComposer({
  id,
  occasion,
  person,
  onSaid,
  onSkip,
}: {
  id: string;
  occasion: OccasionSummary;
  person: OccasionPerson;
  onSaid: () => void;
  onSkip: () => void;
}) {
  const first = firstNameOf(person.name);
  const [text, setText] = useKeptText(occasion, person.partner_id);
  const [replyTo, setReplyTo] = React.useState<ReplyTarget | null>(null);
  const [copied, setCopied] = React.useState<"yes" | "failed" | null>(null);
  const [handedOver, setHandedOver] = React.useState(false);
  // Diadi's message as it went into the box, with what it was made from.
  const [filled, setFilled] = React.useState<Filled | null>(null);
  const contextQuery = useWriteContext(person.partner_id);
  const startTalk = useStartTalkWithGoal(person.partner_id);
  const write = (next: string) => {
    setText(next);
    setCopied(null);
  };
  // Only a greeting: nothing of yours in it yet.
  const bare = (words: string) =>
    !words.trim() ||
    occasion.greetings.some((greeting) => words.trim() === greetingTo(greeting, person.name));
  const latest = React.useRef(text);
  React.useEffect(() => {
    latest.current = text;
  }, [text]);
  const here = React.useRef(true);
  React.useEffect(() => {
    here.current = true;
    return () => {
      here.current = false;
    };
  }, []);
  const plainest = occasion.greetings[0] ?? "";
  const greetingNow = openingOf(text, occasion.greetings) ?? plainest;
  const draft = useMutation({
    mutationFn: (words: string) => {
      if (words === OPENED) {
        return askOnce(`${occasion.id}:${plainest}:${person.partner_id}`, () =>
          draftForOccasion(occasion.id, person.partner_id, { greeting: plainest }),
        );
      }
      const again = filled?.text === words;
      return draftForOccasion(occasion.id, person.partner_id, {
        greeting: greetingNow,
        about: again || bare(words) ? "" : words,
        notThis: again ? words : "",
        anyway: true,
      });
    },
    onSuccess: (made) => {
      // Into the box when nothing of yours is there; otherwise it's offered below it.
      const first = made.drafts[0];
      if (!first || !here.current || !bare(latest.current)) return;
      const greeting = openingOf(latest.current, occasion.greetings) ?? plainest;
      const words = openingOf(first.text, occasion.greetings)
        ? withGreeting(first.text, greeting, occasion, person.name)
        : first.text;
      write(words);
      setFilled({ text: words, draft: first, quotes: made.quotes });
      draft.reset();
    },
  });
  // Asked for once, by opening this.
  const asked = React.useRef(false);
  const { mutate } = draft;
  React.useEffect(() => {
    if (asked.current) return;
    asked.current = true;
    if (!bare(latest.current)) return;
    if (!latest.current.trim()) write(greetingTo(plainest, person.name));
    mutate(OPENED);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  const greet = (greeting: string) => {
    const next = withGreeting(text, greeting, occasion, person.name).slice(0, MAX_MESSAGE);
    if (filled?.text === text) setFilled({ ...filled, text: next });
    write(next);
  };
  // Held back, or nothing found and nothing to ask: it says so, and not why.
  const result = draft.data;
  const quiet =
    result?.status === "ready" && !result.missing && !result.live && result.drafts.length === 0;

  // Asked for by opening only, so there's more to ask.
  const canInsist = quiet && !!result?.held_back && draft.variables === OPENED;

  // Nothing to go on: only the question, as nobody asked for more than that.
  const asksForMore =
    result?.status === "ready" && !!result.missing && !result.live && result.drafts.length === 0;

  const empty = !text.trim();
  const outgoing = withQuote(text, replyTo);
  const number = contextQuery.data?.whatsapp_number ?? "";
  const cantOpen = empty || contextQuery.isLoading;
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(outgoing);
      setCopied("yes");
      setHandedOver(true);
    } catch {
      setCopied("failed");
    }
  };

  return (
    <div id={id} className="mt-4 border-t border-border pt-4" data-testid="holiday-composer">
      <div role="group" aria-label="Greeting" className="flex flex-wrap gap-2">
        {occasion.greetings.map((greeting) => (
          <button
            key={greeting}
            type="button"
            aria-pressed={openingOf(text, occasion.greetings) === greeting}
            onClick={() => greet(greeting)}
            className={cn(OUTLINE_ACTION, "aria-pressed:border-primary aria-pressed:bg-primary/10")}
          >
            {greeting}
          </button>
        ))}
      </div>
      {replyTo && (
        <ReplyQuote
          to={replyTo}
          name={person.name}
          className="mt-3"
          onRemove={() => {
            setReplyTo(null);
            setCopied(null);
          }}
        />
      )}
      <Textarea
        rows={3}
        maxLength={MAX_MESSAGE}
        value={text}
        onChange={(event) => {
          write(event.target.value);
          if (!event.target.value.trim()) setFilled(null);
        }}
        aria-label={`Your message to ${first}`}
        placeholder={`What you'll send to ${first}`}
        className="mt-3 max-h-[50vh] min-h-24 rounded-2xl font-serif text-lg [field-sizing:content] md:text-lg"
      />
      <span role="status" className="sr-only">
        {filled?.text === text ? "Diadi wrote a message for you to check." : ""}
      </span>
      {filled && !empty && (
        <Sources point={filled.draft} analysis={filled} name={person.name} />
      )}
      <button
        type="button"
        className={cn(SOFT_ACTION, "mt-3")}
        disabled={draft.isPending}
        onClick={() => draft.mutate(text)}
      >
        <Sparkles className="h-4 w-4" aria-hidden="true" />
        {draft.isPending ? "Finding the words…" : canInsist ? "Write one anyway" : "Help me word it"}
      </button>
      {quiet && (
        <p role="status" className="mt-3 text-sm text-muted-foreground">
          {canInsist ? "Diadi held back on this one." : "Diadi has no message for this one."}
        </p>
      )}
      {asksForMore && (
        <div role="status" className="mt-3 text-sm" data-testid="draft-missing">
          {result.uses_chat && (
            <p className="text-muted-foreground">Nothing in your chat made a good message.</p>
          )}
          <p className="font-semibold">{result.missing}</p>
        </div>
      )}
      {!quiet && !asksForMore && (
        <Drafts
          partner={{ id: person.partner_id, name: person.name }}
          draft={draft}
          onUse={(words, to) => {
            const used = result?.drafts.find((item) => item.text === words);
            write(words);
            setFilled(used && result ? { text: words, draft: used, quotes: result.quotes } : null);
            setReplyTo(to);
            draft.reset();
          }}
          onCall={startTalk}
        />
      )}
      <div className="mt-4 flex flex-wrap items-center gap-2">
        <a
          href={cantOpen ? undefined : `https://wa.me/${number}?text=${encodeURIComponent(outgoing)}`}
          target="_blank"
          rel="noopener noreferrer"
          aria-disabled={cantOpen}
          onClick={(event) => {
            if (cantOpen) event.preventDefault();
            else setHandedOver(true);
          }}
          className={cn(
            "inline-flex min-h-12 flex-1 items-center justify-center gap-2 whitespace-nowrap rounded-full bg-foreground px-3 text-base font-bold text-background transition-colors hover:bg-foreground/90 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 sm:flex-none sm:px-6",
            cantOpen && "pointer-events-none opacity-50",
          )}
        >
          <MessageCircle className="h-5 w-5" aria-hidden="true" />
          Open in WhatsApp
        </a>
        <button
          type="button"
          className={cn(OUTLINE_ACTION, "min-h-12 sm:px-5")}
          disabled={empty}
          onClick={copy}
        >
          {copied === "yes" ? (
            <Check className="h-4 w-4" aria-hidden="true" />
          ) : (
            <Copy className="h-4 w-4" aria-hidden="true" />
          )}
          <span aria-live="polite">{copied === "yes" ? "Copied" : "Copy"}</span>
        </button>
      </div>
      {copied === "failed" && (
        <p role="alert" className="mt-2 text-sm text-destructive">
          Your browser didn&apos;t let Diadi copy it. Select the message and copy it yourself.
        </p>
      )}
      {contextQuery.data && !number && (
        <p className="mt-2 text-xs text-muted-foreground">
          Diadi has no number for {first}: choose the chat in WhatsApp.
        </p>
      )}
      {handedOver && (
        <p role="status" className="mt-3 flex flex-wrap items-center gap-x-3 text-sm">
          Did you send it?
          <button type="button" onClick={onSaid} className={TEXT_ACTION}>
            <Check className="h-4 w-4" aria-hidden="true" />
            Yes, sent
          </button>
        </p>
      )}
      <button type="button" onClick={onSkip} className={cn(TEXT_ACTION, "mt-1 text-sm")}>
        Leave {first} out
      </button>
    </div>
  );
}
