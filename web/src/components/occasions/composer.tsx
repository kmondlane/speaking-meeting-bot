"use client";

import * as React from "react";
import { useMutation } from "@tanstack/react-query";
import { Check, Copy, Loader2, MessageCircle, RotateCcw, Sparkles } from "lucide-react";
import { Textarea } from "@/components/ui/textarea";
import { Sources, useStartTalkWithGoal } from "@/components/partners/analysis";
import { useWriteContext } from "@/components/write/context";
import { useKeepChange } from "@/components/write/changes";
import { Drafts, withMore } from "@/components/write/drafts";
import { OUTLINE_ACTION, SOFT_ACTION, TEXT_ACTION } from "@/components/write/styles";
import { firstNameOf } from "@/components/write/suggestions";
import { draftForOccasion } from "@/lib/api";
import type { OccasionDrafts, OccasionPerson, OccasionSummary } from "@/lib/api/types";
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
// Said by pressing "Write some anyway", and by nothing else.
const ANYWAY = "\u0001";
const firstAsks = new Map<string, Promise<OccasionDrafts>>();

/** The first messages for someone, asked for once in this tab: opening theirs
 * again, or pressing twice, waits for the same ones. A failure is asked again. */
function askOnce(key: string, ask: () => Promise<OccasionDrafts>): Promise<OccasionDrafts> {
  const before = firstAsks.get(key);
  if (before) return before;
  const made = ask();
  keep(key, made);
  return made;
}

function keep(key: string, made: Promise<OccasionDrafts>) {
  const forget = () => {
    if (firstAsks.get(key) === made) firstAsks.delete(key);
  };
  firstAsks.set(key, made);
  made.then((result) => result.status !== "ready" && forget(), forget);
}

/** Others, asked for by pressing: opening theirs again shows these too, under
 * those before. */
function askAgain(key: string, ask: () => Promise<OccasionDrafts>): Promise<OccasionDrafts> {
  const before = firstAsks.get(key);
  const made = ask();
  keep(
    key,
    made.then(
      async (result) => {
        const earlier = await before?.catch(() => undefined);
        if (result.status !== "ready" || (result.drafts.length === 0 && !result.held_back)) {
          return earlier ?? result;
        }
        return earlier?.drafts.length && result.drafts.length ? withMore(earlier, result) : result;
      },
      (error) => {
        if (before) return before;
        throw error;
      },
    ),
  );
  return made;
}

/** As many of them as may be sent along, the latest first. */
function upTo(limit: number, texts: string[]): string {
  let all = "";
  for (const text of texts) {
    const next = all ? `${all}\n${text}` : text;
    if (next.length > limit) break;
    all = next;
  }
  return all;
}

interface Filled {
  text: string;
  draft: OccasionDrafts["drafts"][number];
  quotes: OccasionDrafts["quotes"];
}

const XMAS = "(?:christmas|x-?mas)";
// After the day, in words of one's own: "hope you had a great xmas", "hope
// christmas was good" (_given in core/holiday_messages.py).
const HOPED =
  `hope (?:you|u|ya|y'?all|(?:you|u) and (?:the|your) (?:fam|family)) (?:had|have) (?:an?|the) (?:\\w+ ){0,2}${XMAS}|` +
  `hope (?:your )?${XMAS} (?:was|is|went|treated (?:you|u))(?: (?:good|great|well|lovely|nice|fun))?`;

/** Where a message gives one of the greetings, as it is written there: first or
 * last, "merry xmas" too. */
function greetingIn(text: string, greetings: string[]) {
  for (const greeting of greetings) {
    const wording = greeting.replace(/christmas/i, XMAS);
    const found = new RegExp(/^hope/i.test(greeting) ? `${wording}|${HOPED}` : wording, "i").exec(text);
    if (found) return { greeting, at: found.index, said: found[0] };
  }
  return undefined;
}

/** Another greeting on the same message, where the first was and in lower case
 * if that was: the other words stay. */
function withGreeting(text: string, greeting: string, occasion: OccasionSummary, name: string) {
  const now = greetingIn(text, occasion.greetings);
  if (now?.greeting === greeting) return text;
  if (now) {
    const next = now.said === now.said.toLowerCase() ? greeting.toLowerCase() : greeting;
    return text.slice(0, now.at) + next + text.slice(now.at + now.said.length);
  }
  return `${greetingTo(greeting, name)}${text.trim() && ` ${text.trimStart()}`}`;
}

/**
 * A message to one person, on the holiday's page. Opening it asks Diadi for a
 * few to choose from, from your chat with them (core/holiday_messages.py). A
 * plain greeting is in the box from the start: only you change it, by picking
 * one, or typing. You send it from your own WhatsApp.
 */
export function HolidayComposer({
  id,
  occasion,
  person,
  onSaid,
}: {
  id: string;
  occasion: OccasionSummary;
  person: OccasionPerson;
  onSaid: () => void;
}) {
  const first = firstNameOf(person.name);
  const [text, setText] = useKeptText(occasion, person.partner_id);
  const [copied, setCopied] = React.useState<"yes" | "failed" | null>(null);
  const [handedOver, setHandedOver] = React.useState(false);
  // The messages to choose from, and the one picked as it went into the box.
  const [options, setOptions] = React.useState<OccasionDrafts | null>(null);
  // Your own words that they are for, when you had written some.
  const [wordedFrom, setWordedFrom] = React.useState<string | null>(null);
  // Whether the ones on their way go under those there are.
  const [adding, setAdding] = React.useState(false);
  const [filled, setFilled] = React.useState<Filled | null>(null);
  // Your own words, kept when one of them takes their place, to bring back.
  const [replaced, setReplaced] = React.useState<string | null>(null);
  // Asked for after Diadi held back.
  const [insisted, setInsisted] = React.useState(false);
  // Every message offered here, the latest first, so others are really others.
  const seen = React.useRef<string[]>([]);
  // From the press itself: a second tap can come before the button is off.
  const asking = React.useRef(false);
  const send = React.useRef<HTMLDivElement>(null);
  const contextQuery = useWriteContext(person.partner_id);
  const startTalk = useStartTalkWithGoal(person.partner_id);
  const keepChange = useKeepChange(person.partner_id, Boolean(contextQuery.data?.trying));
  const write = (next: string) => {
    setText(next);
    setCopied(null);
  };
  // Only a greeting: nothing of yours in it yet.
  const bare = (words: string) =>
    !words.trim() ||
    occasion.greetings.some((greeting) => words.trim() === greetingTo(greeting, person.name));
  const plainest = occasion.greetings[0] ?? "";
  const greetingNow = greetingIn(text, occasion.greetings)?.greeting ?? plainest;
  const firstKey = `${occasion.id}:${plainest}:${person.partner_id}`;
  const draft = useMutation({
    mutationFn: (words: string) => {
      // Opened, not asked for.
      if (words === OPENED) {
        return askOnce(firstKey, () =>
          draftForOccasion(occasion.id, person.partner_id, { greeting: plainest }),
        );
      }
      if (yours && words !== ANYWAY) {
        return draftForOccasion(occasion.id, person.partner_id, {
          greeting: greetingNow,
          about: yours,
          notThis: again ? upTo(MAX_MESSAGE, seen.current) : undefined,
        });
      }
      return askAgain(firstKey, () =>
        draftForOccasion(occasion.id, person.partner_id, {
          greeting: greetingNow,
          notThis: upTo(MAX_MESSAGE, seen.current),
          anyway: insisted || words === ANYWAY,
        }),
      );
    },
    onSuccess: (made, words) => {
      if (made.drafts.length > 0) {
        setOptions((before) => (adding && before ? withMore(before, made) : made));
        if (words === OPENED || words === ANYWAY) setWordedFrom(null);
        else if (!adding) setWordedFrom(asked.current);
        seen.current = [...made.drafts.map((item) => item.text), ...seen.current];
      } else if (made.held_back) {
        setOptions(null);
      }
    },
    onSettled: () => {
      asking.current = false;
    },
  });
  // Your own words as last asked about, if any.
  const asked = React.useRef<string | null>(null);
  // Asked for once, by opening this.
  const opened = React.useRef(false);
  const { mutate } = draft;
  React.useEffect(() => {
    if (opened.current) return;
    opened.current = true;
    // What you began isn't talked over, but what you could choose from comes back.
    if (!bare(text) && !firstAsks.has(firstKey)) return;
    if (!text.trim()) write(greetingTo(plainest, person.name));
    asking.current = true;
    mutate(OPENED);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  /** One of them, with the greeting that is in the box. */
  const worded = (words: string) =>
    greetingIn(words, occasion.greetings)
      ? withGreeting(words, greetingNow, occasion, person.name)
      : words;
  const pick = (item: OccasionDrafts["drafts"][number]) => {
    const words = worded(item.text);
    if (!untouched) setReplaced(text);
    write(words);
    setFilled({ text: words, draft: item, quotes: options?.quotes ?? {} });
  };
  // Picked: what comes next is sending it, below the others and the box.
  const picked = filled?.draft;
  React.useEffect(() => {
    if (picked) send.current?.scrollIntoView({ block: "nearest" });
  }, [picked]);
  // Diadi's words as they came, so asking again asks for others.
  const untouched =
    bare(text) || filled?.text === text || !!options?.drafts.some((item) => worded(item.text) === text);
  // What is in the box is what they were made for, or one of them.
  const sameWords = !!options && !!wordedFrom && !bare(text) && (untouched || text === wordedFrom);
  const again = !!options && (sameWords || untouched);
  // Your own words to go on: those they were made for, or new ones.
  const yours = sameWords ? wordedFrom : untouched ? null : text;
  const greet = (greeting: string) => {
    const next = withGreeting(text, greeting, occasion, person.name).slice(0, MAX_MESSAGE);
    if (filled?.text === text) setFilled({ ...filled, text: next });
    write(next);
  };
  // Held back: it says so, and not why.
  const result = draft.data;
  const quiet =
    result?.status === "ready" && !result.missing && !result.live && result.drafts.length === 0;
  // Once, by its own button, and only while there are no words of yours to go on.
  const heldBack = quiet && !!result?.held_back && !insisted;
  const canInsist = heldBack && untouched;
  // Asked for all the same, and still no: only your own words change that.
  const refused = quiet && !!result?.held_back && insisted && untouched;

  // Nothing to go on: only the question, as nobody asked for more than that.
  const asksForMore =
    result?.status === "ready" && !!result.missing && !result.live && result.drafts.length === 0;

  const empty = !text.trim();
  const number = contextQuery.data?.whatsapp_number ?? "";
  const cantOpen = empty || contextQuery.isLoading;
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(text);
      setCopied("yes");
      setHandedOver(true);
      keepChange(filled, text, "copied");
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
            aria-pressed={greetingIn(text, occasion.greetings)?.greeting === greeting}
            onClick={() => greet(greeting)}
            className={cn(OUTLINE_ACTION, "aria-pressed:border-primary aria-pressed:bg-primary/10")}
          >
            {greeting}
          </button>
        ))}
      </div>
      {draft.isPending && (
        <p role="status" className="mt-4 flex items-center gap-2 text-sm font-semibold">
          <Loader2 className="h-4 w-4 animate-spin text-secondary" aria-hidden="true" />
          Writing your messages…
        </p>
      )}
      <span role="status" className="sr-only">
        {!draft.isPending && options ? `${options.drafts.length} to choose from` : ""}
      </span>
      {(!draft.isPending || adding) && options && (
        <div
          role="group"
          aria-label={`Messages for ${first}`}
          className="mt-4 space-y-2"
          data-testid="holiday-options"
        >
          {options.drafts.map((item) => (
            <button
              key={item.text}
              type="button"
              aria-pressed={filled?.draft.text === item.text}
              onClick={() => pick(item)}
              className="block w-full whitespace-pre-line rounded-2xl border border-border/60 p-4 text-left font-serif text-base leading-snug transition-colors hover:bg-muted/60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 aria-pressed:border-primary aria-pressed:bg-primary/10"
            >
              {worded(item.text)}
            </button>
          ))}
        </div>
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
        className="mt-3 max-h-[50vh] scroll-mb-28 min-h-24 rounded-2xl font-serif text-lg [field-sizing:content] md:text-lg"
      />
      {replaced && (
        <button
          type="button"
          onClick={() => {
            write(replaced);
            setFilled(null);
            setReplaced(null);
          }}
          className={cn(TEXT_ACTION, "mt-1 text-sm")}
        >
          <RotateCcw className="h-4 w-4" aria-hidden="true" />
          Bring my words back
        </button>
      )}
      {filled && !empty && (
        <Sources point={filled.draft} analysis={filled} name={person.name} />
      )}
      <button
        type="button"
        className={cn(SOFT_ACTION, "mt-3")}
        disabled={draft.isPending || refused}
        onClick={() => {
          if (asking.current) return;
          asking.current = true;
          setAdding(again);
          asked.current = yours;
          if (canInsist) setInsisted(true);
          draft.mutate(canInsist ? ANYWAY : text);
        }}
      >
        <Sparkles className="h-4 w-4" aria-hidden="true" />
        {canInsist
          ? "Write some anyway"
          : again
            ? "More options"
            : "Help me word it"}
      </button>
      {quiet && (
        <p role="status" className="mt-3 text-sm text-muted-foreground">
          {heldBack
            ? "Diadi held back on this one."
            : result?.as_it_is
              ? "Diadi would send yours as it is."
              : options
                ? "Diadi has no others for this one."
                : "Diadi has no message for this one."}
        </p>
      )}
      {asksForMore && (
        <div role="status" className="mt-3 text-sm" data-testid="draft-missing">
          {result.uses_chat && !options && (
            <p className="text-muted-foreground">Nothing in your chat made a good message.</p>
          )}
          <p className="font-semibold">{result.missing}</p>
        </div>
      )}
      {(draft.isError || (result && result.status !== "ready")) && (
        <Drafts
          partner={{ id: person.partner_id, name: person.name }}
          draft={draft}
          onUse={write}
          onCall={startTalk}
        />
      )}
      <div ref={send} className="mt-4 flex scroll-mb-28 flex-wrap items-center gap-2">
        <a
          href={cantOpen ? undefined : `https://wa.me/${number}?text=${encodeURIComponent(text)}`}
          target="_blank"
          rel="noopener noreferrer"
          aria-disabled={cantOpen}
          onClick={(event) => {
            if (cantOpen) event.preventDefault();
            else {
              setHandedOver(true);
              keepChange(filled, text, "opened");
            }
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
    </div>
  );
}
