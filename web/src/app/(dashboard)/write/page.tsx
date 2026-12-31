"use client";

import * as React from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useMutation, useQuery } from "@tanstack/react-query";
import {
  ArrowLeft,
  ArrowRight,
  Check,
  ChevronRight,
  Copy,
  Lock,
  MessageCircle,
  PenLine,
  Phone,
  PhoneCall,
  RotateCcw,
  Sparkles,
  X,
} from "lucide-react";
import { cn } from "@/lib/utils";
import { gapsIn } from "@/lib/gaps";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { EmptyState } from "@/components/common";
import { InlineErrorFallback } from "@/components/error";
import { PartnerAvatar } from "@/components/partners";
import { Sources, usePartnerAnalysis, useStartTalkWithGoal } from "@/components/partners/analysis";
import {
  Dismiss,
  KindTag,
  SuggestionsState,
  WRITE_ABOUT_KEY,
  YouSend,
  callWarranted,
  firstNameOf,
  suggestionAction,
  writePath,
} from "@/components/write/suggestions";
import { Changes, isGemma, modelName, useKeepChange, type Wrote } from "@/components/write/changes";
import { Drafts, FAILED, NO_MODEL, withMore } from "@/components/write/drafts";
import { OUTLINE_ACTION, SOFT_ACTION, TEXT_ACTION } from "@/components/write/styles";
import { ReplyQuote, replyTarget, withQuote, type ReplyTarget } from "@/components/write/reply";
import {
  WriteContextPanel,
  WriteIdeasList,
  useWriteContext,
  useWriteIdeas,
} from "@/components/write/context";
import {
  checkMessage,
  draftMessage,
  getChatGlances,
  getPartner,
  listPartners,
  markSuggestion,
  parseError,
  shouldRetryQuery,
} from "@/lib/api";
import type {
  ChatAnalysis,
  ChatGlance,
  MessageAbout,
  MessageDrafts,
  MessageSuggestion,
  PartnerDetail,
  PartnerSummary,
  ToneLevel,
  ToneLevelWord,
  WriteIdea,
} from "@/lib/api/types";

const MAX_MESSAGE = 1500;
const OPEN_ACTION =
  "inline-flex min-h-12 flex-1 items-center justify-center gap-2 whitespace-nowrap rounded-full bg-foreground px-3 text-base font-bold text-background transition-colors hover:bg-foreground/90 sm:flex-none sm:px-6 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2";
/** Say how much room is left once this little is. */
const NEARLY_FULL = 200;

/**
 * Write: the first of the navigation's two buttons (Write and Call).
 * Pick someone, then find the words with Diadi's help, all in one section:
 * what it suggests from your chat is where your message can start, and Diadi
 * can word it for you and check how it might land. A message that answers one of theirs is shown,
 * copied and opened as a reply to it. Diadi never sends anything; you send it from your own
 * WhatsApp. Only you see any of it.
 */
export default function WritePage() {
  return (
    <React.Suspense fallback={null}>
      <Write />
    </React.Suspense>
  );
}

function Write() {
  const params = useSearchParams();
  const partnerId = params.get("partner");
  if (partnerId) return <WriteTo partnerId={partnerId} suggestionId={params.get("s")} />;
  return <PickSomeone />;
}

// ---------------------------------------------------------------------------
// Who to write to
// ---------------------------------------------------------------------------

function PickSomeone() {
  const partners = useQuery({
    queryKey: ["partners"],
    queryFn: listPartners,
    retry: (failureCount, err) => shouldRetryQuery(failureCount, err, 2),
  });
  const people = (partners.data?.partners ?? []).filter((partner) => partner.source !== "talk");
  const fromTalks = (partners.data?.partners ?? []).length - people.length;
  const glancesQuery = useQuery({
    queryKey: ["chat-glances"],
    queryFn: getChatGlances,
    enabled: people.length > 0,
    retry: false,
  });
  const glances: Record<string, ChatGlance> = Object.fromEntries(
    (glancesQuery.data?.people ?? []).map((glance) => [glance.partner_id, glance]),
  );
  // People Diadi has something for come first.
  // Until Diadi knows who they are, the list waits: a row never moves as you reach for it.
  const loading = partners.isLoading || (people.length > 0 && glancesQuery.isLoading);
  const ordered = people
    .map((partner, index) => ({ partner, index }))
    .sort(
      (a, b) =>
        Number(Boolean(glances[b.partner.id]?.suggestion)) -
          Number(Boolean(glances[a.partner.id]?.suggestion)) || a.index - b.index,
    )
    .map(({ partner }) => partner);

  return (
    <div className="page page-wide space-y-6">
      <header>
        <h1 className="font-serif text-3xl font-semibold md:text-4xl">Write</h1>
        <p className="mt-2 max-w-prose text-muted-foreground">
          Who do you want to write to?
        </p>
      </header>

      {loading && (
        <div className="grid grid-cols-1 gap-3 lg:grid-cols-2 lg:gap-4" aria-busy="true">
          {[0, 1, 2, 3].map((i) => (
            <div key={i} className="h-20 animate-pulse rounded-[24px] bg-muted motion-reduce:animate-none" />
          ))}
        </div>
      )}
      {partners.error && (
        <InlineErrorFallback
          message={parseError(partners.error).message}
          onRetry={() => partners.refetch()}
        />
      )}

      {partners.data && people.length === 0 && (
        <EmptyState
          icon={<PenLine className="h-8 w-8" aria-hidden="true" />}
          title="Nobody to write to yet"
          description="Add someone, or bring your people in from WhatsApp."
          action={{ label: "Add someone", href: "/partners/new" }}
        />
      )}

      {!loading && ordered.length > 0 && (
        <ul className="grid grid-cols-1 gap-3 lg:grid-cols-2 lg:gap-4" aria-label="Your people">
          {ordered.map((partner) => (
            <PersonRow key={partner.id} partner={partner} glance={glances[partner.id]} />
          ))}
        </ul>
      )}

      {!loading && fromTalks > 0 && (
        <p className="text-sm text-muted-foreground">
          {fromTalks === 1 ? "One person you know" : `${fromTalks} people you know`} only from a
          call {fromTalks === 1 ? "isn't" : "aren't"} listed: write to them in that call&apos;s
          follow-ups, which you both see.
        </p>
      )}

      <p className="flex items-start gap-1.5 text-xs text-muted-foreground">
        <Lock className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
        Only you see what Diadi suggests. It never sends anything for you.
      </p>
    </div>
  );
}

function PersonRow({ partner, glance }: { partner: PartnerSummary; glance?: ChatGlance }) {
  const suggestion = glance?.suggestion;
  return (
    <li>
      <Link
        href={writePath(partner.id, suggestion?.id)}
        data-testid={`write-to-${partner.name}`}
        className="flex h-full items-center gap-4 rounded-[24px] bg-card p-4 shadow-card transition-colors hover:bg-muted/40 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2"
      >
        <PartnerAvatar
          partnerId={partner.id}
          name={partner.name}
          hasPhoto={partner.has_photo}
          className="h-12 w-12 shrink-0 text-lg"
        />
        <span className="min-w-0 flex-1">
          <span className="flex flex-wrap items-center gap-2">
            <span className="truncate font-serif text-lg font-semibold">{partner.name}</span>
            {suggestion && <KindTag kind={suggestion.kind} />}
          </span>
          <span className="mt-0.5 block text-sm text-muted-foreground">
            {suggestion ? suggestion.reason : "Start from your own words"}
          </span>
        </span>
        <ChevronRight className="h-5 w-5 shrink-0 text-muted-foreground" aria-hidden="true" />
      </Link>
    </li>
  );
}

// ---------------------------------------------------------------------------
// Writing to one person
// ---------------------------------------------------------------------------

function WriteTo({ partnerId, suggestionId }: { partnerId: string; suggestionId: string | null }) {
  const partner = useQuery({
    queryKey: ["partners", partnerId],
    queryFn: () => getPartner(partnerId),
    retry: (failureCount, err) => shouldRetryQuery(failureCount, err, 2),
  });
  return (
    <div className="page page-wide space-y-6">
      <Link
        href="/write"
        aria-label="Back to Write"
        className="flex h-11 w-11 items-center justify-center rounded-full bg-card shadow-sm transition-colors hover:bg-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
      >
        <ArrowLeft className="h-5 w-5" aria-hidden="true" />
      </Link>
      {partner.isLoading && <div className="h-48 animate-pulse rounded-[2rem] bg-muted motion-reduce:animate-none" aria-busy="true" />}
      {partner.error && (
        <InlineErrorFallback
          message={parseError(partner.error).message}
          onRetry={() => partner.refetch()}
        />
      )}
      {partner.data &&
        (partner.data.source === "talk" ? (
          <FromATalk partner={partner.data} />
        ) : (
          <Composer partner={partner.data} suggestionId={suggestionId} />
        ))}
    </div>
  );
}

/** Someone who invited you, and whom you haven't added: the shared follow-ups
 * are where to write. */
function FromATalk({ partner }: { partner: PartnerDetail }) {
  return (
    <section className="rounded-[24px] bg-card p-6 shadow-card">
      <h1 className="font-serif text-2xl font-semibold">Write to {partner.name}</h1>
      <p className="mt-2 text-muted-foreground">
        You know {firstNameOf(partner.name)} from a call. Write to them in that call&apos;s
        follow-ups, which you both see.
      </p>
      <Link
        href={`/partners/${partner.id}`}
        className={cn(TEXT_ACTION, "mt-4")}
      >
        Open {firstNameOf(partner.name)}&apos;s page
        <ArrowRight className="h-4 w-4" aria-hidden="true" />
      </Link>
    </section>
  );
}

/** What was in the box before a suggestion took its place. */
interface Replaced {
  text: string;
  from: MessageSuggestion | null;
  idea: WriteIdea | null;
  replyTo: ReplyTarget | null;
  about: string;
  gaps: string[];
  wrote: Wrote | null;
}

/** What was in the box, and what it went with, when Diadi was asked to word it. */
type Ask = MessageAbout & { message: string; more?: boolean };

function Composer({ partner, suggestionId }: { partner: PartnerDetail; suggestionId: string | null }) {
  const first = firstNameOf(partner.name);
  const analysis = usePartnerAnalysis(partner).data;
  const startTalk = useStartTalkWithGoal(partner.id);
  // Beside the message: how things stand, the last messages and what's open.
  const contextQuery = useWriteContext(partner.id);
  const context = contextQuery.data;
  // Things to say, once the read has looked for signs someone may be at risk.
  const ideasQuery = useWriteIdeas(
    partner.id,
    analysis?.status === "ready" && !analysis.safety && !analysis.muted && Boolean(analysis.drafts),
  );
  const [text, setText] = React.useState("");
  // The suggestion the message started from, so copying it can be counted.
  const [from, setFrom] = React.useState<MessageSuggestion | null>(null);
  // Or the thing you could say. Either stays with the message while you change it.
  const [idea, setIdea] = React.useState<WriteIdea | null>(null);
  const [copied, setCopied] = React.useState<"yes" | "failed" | null>(null);
  // Your own words, kept when a suggestion takes their place, to bring back.
  const [replaced, setReplaced] = React.useState<Replaced | null>(null);
  // Whether what's in the box is yours, or a suggestion as Diadi wrote it.
  const [typed, setTyped] = React.useState(false);
  const box = React.useRef<HTMLTextAreaElement>(null);
  // The gaps ("[day]") in what Diadi wrote: with one still in the message, it
  // can't be copied or opened in WhatsApp. Brackets of your own are yours.
  const [gaps, setGaps] = React.useState<string[]>([]);
  // The message as Diadi put it in the box, while what's there comes from it.
  const [wrote, setWrote] = React.useState<Wrote | null>(null);
  const keepChange = useKeepChange(partner.id, Boolean(context?.trying));
  const [stopped, setStopped] = React.useState(false);
  // The message of theirs this one answers, and whether it goes along on top.
  const [replyTo, setReplyTo] = React.useState<ReplyTarget | null>(null);
  const [quoting, setQuoting] = React.useState(true);
  // What it's about, when you came from a goal or a next step.
  const [about, setAbout] = React.useState("");
  // What Diadi wrote to choose from, and what it was asked for.
  const [offered, setOffered] = React.useState<{ ask: Ask; made: MessageDrafts } | null>(null);
  const draft = useMutation({
    mutationFn: ({ more, ...ask }: Ask) =>
      draftMessage(partner.id, {
        ...ask,
        not_these: more ? offered?.made.drafts.map((item) => item.text).slice(-30) : [],
      }),
    onMutate: ({ more }) => {
      if (!more) setOffered(null);
    },
    onSuccess: (made, ask) => {
      if (made.status === "help") setOffered(null);
      else if (made.status === "ready") {
        setOffered((before) =>
          ask.more && before ? { ...before, made: withMore(before.made, made) } : { ask, made },
        );
      }
    },
  });
  const check = useMutation({
    mutationFn: ({ text: message, ...about }: MessageAbout & { text: string }) =>
      checkMessage(partner.id, message, about),
  });

  const put = (next: string) => {
    setText(next);
    setCopied(null);
    setStopped(false);
    check.reset();
  };
  const edit = (next: string) => {
    put(next);
    setTyped(true);
    // Emptied: what comes next is yours from the first word.
    if (!next.trim()) setWrote(null);
  };
  /** Puts words in the box. `start` is what they were started from; without it
   * they are another way to say what is there, and still about the same. */
  const use = (
    words: string,
    to: ReplyTarget | null,
    start?: { suggestion?: MessageSuggestion; idea?: WriteIdea },
  ) => {
    if (typed && text.trim() && text !== words) setReplaced({ text, from, idea, replyTo, about, gaps, wrote });
    put(words);
    // Brackets you typed yourself, and had back in a draft, are still yours.
    const yours = typed ? gapsIn(text).filter((gap) => !gaps.includes(gap)) : [];
    setGaps(gapsIn(words).filter((gap) => !yours.includes(gap)));
    setTyped(false);
    setWrote({ text: words, readBy: start?.suggestion && analysis?.read_by });
    if (start) {
      setFrom(start.suggestion ?? null);
      setIdea(start.idea ?? null);
      if (start.idea) setAbout(start.idea.title);
      // What an idea was about goes with it.
      else if (idea) setAbout("");
    }
    setReplyTo(to);
    box.current?.focus({ preventScroll: true });
    const still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    // What it starts from shows above the message: scroll once it does.
    requestAnimationFrame(() =>
      box.current?.scrollIntoView({ block: "center", behavior: still ? "auto" : "smooth" }),
    );
  };
  const bringBack = () => {
    if (!replaced) return;
    edit(replaced.text);
    // Changes made to the suggestion are your words too: they wait in turn.
    setReplaced(typed && text.trim() && text !== replaced.text ? { text, from, idea, replyTo, about, gaps, wrote } : null);
    setFrom(replaced.from);
    setIdea(replaced.idea);
    setReplyTo(replaced.replyTo);
    setAbout(replaced.about);
    setGaps(replaced.gaps);
    setWrote(replaced.wrote);
    box.current?.focus({ preventScroll: true });
  };

  // Arriving from a suggestion ("Write it" on the person's page or home):
  // start with its draft, once.
  const started = React.useRef(false);
  React.useEffect(() => {
    if (started.current || !suggestionId || analysis?.status !== "ready") return;
    started.current = true;
    // You began before Diadi had read the chat: your words stay.
    if (box.current?.value.trim()) return;
    const picked = analysis.suggestions.find((s) => s.id === suggestionId);
    if (picked) {
      setText(picked.draft);
      setGaps(gapsIn(picked.draft));
      setWrote({ text: picked.draft, readBy: analysis.read_by });
      setFrom(picked);
      setReplyTo(replyTarget(picked.reply_to, analysis.quotes));
    }
  }, [analysis, suggestionId]);

  // Arriving from a step or a goal: what it's about comes along, once.
  React.useEffect(() => {
    try {
      const carried = window.sessionStorage.getItem(WRITE_ABOUT_KEY(partner.id));
      if (carried) setAbout(carried);
      window.sessionStorage.removeItem(WRITE_ABOUT_KEY(partner.id));
    } catch {
      // Private browsing without storage: it just starts empty.
    }
  }, [partner.id]);

  const mark = (action: "copied" | "opened") => {
    if (from) markSuggestion(partner.id, from.id, { action, kind: from.kind }).catch(() => undefined);
    // Your words only, without the quote of theirs that goes on top.
    keepChange(wrote, text, action);
  };
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(outgoing);
      setCopied("yes");
      mark("copied");
    } catch {
      setCopied("failed");
    }
  };

  const applyChange = () => {
    const change = check.data?.refinement;
    if (!change) return;
    const quote = change.quote.replace(/^["'“”.…\s]+|["'“”.…\s]+$/g, "");
    const flat = text.includes(quote) ? text : text.split(/\s+/).join(" ");
    edit(flat.replace(quote, () => change.instead));
    setGaps((before) => [...before, ...gapsIn(change.instead)]);
  };

  const ready = analysis?.status === "ready" ? analysis : undefined;
  const empty = !text.trim();
  const unfilled = gaps.find((gap) => text.includes(gap));
  /** Selects the gap, so that typing fills it. */
  const fillIn = (gap: string) => {
    const at = text.indexOf(gap);
    setStopped(true);
    box.current?.focus();
    box.current?.setSelectionRange(at, at + gap.length);
  };
  const left = MAX_MESSAGE - text.length;
  // What copying and opening WhatsApp hand over: your words and the reply's target.
  const outgoing = withQuote(text, quoting ? replyTo : null);
  // With their number, WhatsApp opens at your chat with them; without it, you
  // choose the chat there. Until Diadi knows which, the button waits.
  const number = context?.whatsapp_number ?? "";
  const cantOpen = empty || contextQuery.isLoading;
  // When it's been quiet, or after a tense exchange, an ordinary phone call
  // is another way to get in touch. Only with their number; the server says
  // nothing where someone may be at risk or suggestions are muted.
  const ring = number ? (context?.ring ?? null) : null;
  const start = from ?? idea;
  const goesWith: MessageAbout = {
    about,
    reply_to: replyTo?.message_id ?? null,
    started_from: start ? [{ id: start.id, cites: start.cites }] : [],
  };
  // Still what Diadi was asked about, or one of its own: then others are wanted.
  const asked = offered?.ask;
  const sameAgain =
    Boolean(offered?.made.drafts.length) &&
    asked?.about === about &&
    (offered?.made.drafts.some((item) => item.text === text) ||
      (asked?.message === text.trim() &&
        asked.reply_to === goesWith.reply_to &&
        asked.started_from?.[0]?.id === start?.id));
  const word = () =>
    draft.mutate(
      sameAgain && asked ? { ...asked, more: true } : { ...goesWith, message: text.trim(), more: false },
    );

  // The message comes first. The suggestion it started from stays with it,
  // above the box; the others, or all of them, are below to start from.
  const suggestions = ready?.suggestions ?? [];
  const picked = suggestions.find((s) => s.id === from?.id);
  const others = suggestions.filter((s) => s !== picked);
  const ideas = ready && others.length > 0 && (
    <Ideas
      partner={partner}
      analysis={ready}
      suggestions={others}
      title={picked ? "Or start from" : "Diadi suggests"}
      onUse={(words, suggestion, to) => use(words, to, { suggestion })}
      onCall={startTalk}
    />
  );

  return (
    <div className="space-y-6">
      <header className="flex items-center gap-4">
        <PartnerAvatar
          partnerId={partner.id}
          name={partner.name}
          hasPhoto={partner.has_photo}
          className="h-16 w-16 shrink-0 text-2xl shadow-card ring-2 ring-card"
        />
        <h1 className="min-w-0 font-serif text-3xl font-semibold">Write to {first}</h1>
      </header>

      <div className="grid grid-cols-1 items-start gap-6 lg:grid-cols-[minmax(0,1fr)_22rem]">
      <section
        aria-labelledby="your-message-title"
        className="max-w-3xl rounded-[2rem] border border-primary/20 bg-card p-5 shadow-[0_8px_30px_rgba(0,0,0,0.06)] sm:p-6"
      >
        <h2 id="your-message-title">
          <Label htmlFor="your-message" className="font-serif text-xl font-semibold">
            Your message
          </Label>
        </h2>
        <div className="mt-4 space-y-4 empty:hidden">
          {ready && suggestions.length === 0 && (
            <NoIdeas
              partner={partner}
              analysis={ready}
              others={ideasQuery.isLoading || Boolean(ideasQuery.data?.ideas.length)}
            />
          )}
          {ready?.heated && suggestions.length > 0 && (
            <p className="rounded-2xl bg-muted/60 px-4 py-3 text-sm" data-testid="suggestions-heated">
              Your last messages with {first} are tense. Working that out by text tends to make it
              worse, so Diadi only suggests ways to mend it or to talk.
            </p>
          )}
          {ready && picked && (
            <div data-testid="suggestion" className="rounded-2xl bg-primary/5 p-4">
              <IdeaReason partner={partner} analysis={ready} suggestion={picked} />
              <div className="mt-1 flex flex-wrap items-center gap-2">
                {text !== picked.draft && (
                  <button
                    type="button"
                    onClick={() =>
                      use(picked.draft, replyTarget(picked.reply_to, ready.quotes), { suggestion: picked })
                    }
                    className={SOFT_ACTION}
                  >
                    <RotateCcw className="h-4 w-4" aria-hidden="true" />
                    Put it back
                  </button>
                )}
                <PlanCall suggestion={picked} onCall={startTalk} />
                <Dismiss partnerId={partner.id} suggestion={picked} onDismissed={() => setFrom(null)} />
              </div>
            </div>
          )}
        </div>
        {about && (
          <p className="mt-3 flex items-start gap-2 rounded-2xl bg-muted/60 px-4 py-2 text-sm" data-testid="write-about">
            <span className="min-w-0 flex-1 self-center">
              <span className="text-muted-foreground">About: </span>
              <span className="font-semibold">{about}</span>
            </span>
            <button
              type="button"
              onClick={() => {
                setAbout("");
                setIdea(null);
              }}
              aria-label="It's about something else"
              className="-my-1 -mr-3 flex h-11 w-11 shrink-0 items-center justify-center rounded-full text-muted-foreground hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
            >
              <X className="h-4 w-4" aria-hidden="true" />
            </button>
          </p>
        )}
        {replyTo && (
          <div className="mt-3">
            <p className="mb-1 text-sm font-semibold">Replying to</p>
            <ReplyQuote
              to={replyTo}
              name={partner.name}
              onRemove={() => {
                setReplyTo(null);
                setCopied(null);
              }}
            />
          </div>
        )}
        <Textarea
          id="your-message"
          ref={box}
          rows={5}
          maxLength={MAX_MESSAGE}
          value={text}
          onChange={(event) => edit(event.target.value)}
          placeholder={`What you'll send to ${first}`}
          aria-describedby={left <= NEARLY_FULL ? "your-message-left" : undefined}
          className="mt-3 max-h-[60vh] min-h-36 rounded-2xl font-serif text-lg [field-sizing:content] md:text-lg"
        />
        {left <= NEARLY_FULL && (
          <p id="your-message-left" className="mt-1 text-right text-xs tabular-nums text-muted-foreground">
            {left === 0 ? "No room left" : `${left} ${left === 1 ? "character" : "characters"} left`}
          </p>
        )}
        {replaced && (
          <p role="status" className="mt-1 flex flex-wrap items-center gap-x-3 text-sm text-muted-foreground" data-testid="write-replaced">
            This took the place of something you wrote.
            <button type="button" onClick={bringBack} className={TEXT_ACTION}>
              <RotateCcw className="h-4 w-4" aria-hidden="true" />
              Bring my words back
            </button>
          </p>
        )}
        <div className="mt-3 flex flex-wrap items-center gap-2">
          <button
            type="button"
            className={SOFT_ACTION}
            disabled={(empty && !about) || draft.isPending}
            onClick={word}
          >
            <Sparkles className="h-4 w-4" aria-hidden="true" />
            {draft.isPending ? "Finding the words…" : "Help me word it"}
          </button>
          <button
            type="button"
            className={SOFT_ACTION}
            disabled={empty || check.isPending}
            onClick={() => check.mutate({ ...goesWith, text })}
          >
            <Sparkles className="h-4 w-4" aria-hidden="true" />
            {check.isPending ? "Checking…" : "How might this land?"}
          </button>
        </div>
        {check.isError && (
          <p role="alert" className="mt-3 text-sm text-destructive">
            {parseError(check.error).message}
          </p>
        )}
        {check.data && check.data.status !== "ready" && (
          <p role="status" className="mt-3 text-sm text-muted-foreground">
            {check.data.status === "no_model" ? NO_MODEL : FAILED}
          </p>
        )}
        {check.data?.status === "ready" && (
          <div aria-label="How it might land" role="group" className="mt-4 rounded-3xl bg-muted/50 p-5" data-testid="message-check">
            <h3 className="section-header font-bold">How it might land</h3>
            <dl className="mt-2 divide-y divide-border">
              <Level label="Clarity" level={check.data.clarity} />
              <Level label="Directness" level={check.data.directness} />
              <Level label="Warmth" level={check.data.warmth} />
            </dl>
            {check.data.refinement && (
              <div className="mt-3 rounded-2xl bg-card p-4 text-sm">
                <p>
                  Instead of <span className="font-semibold">&ldquo;{check.data.refinement.quote}&rdquo;</span>,
                  try <span className="font-semibold">&ldquo;{check.data.refinement.instead}&rdquo;</span>.
                </p>
                <p className="mt-1 text-muted-foreground">{check.data.refinement.why}</p>
                <button
                  type="button"
                  onClick={applyChange}
                  className={cn(TEXT_ACTION, "mt-1")}
                >
                  Use this wording
                </button>
              </div>
            )}
          </div>
        )}
        <Drafts
          partner={partner}
          draft={draft}
          offered={offered?.made ?? null}
          onMore={sameAgain ? word : undefined}
          keptChanges={Boolean(context?.trying)}
          onUse={use}
          onCall={startTalk}
        />
        {replyTo && (
          <label className="mt-4 flex min-h-11 cursor-pointer items-center gap-3 text-sm">
            <input
              type="checkbox"
              checked={quoting}
              onChange={(event) => {
                setQuoting(event.target.checked);
                setCopied(null);
              }}
              className="h-5 w-5 shrink-0 accent-primary"
            />
            <span className="font-semibold">Quote {first}&apos;s message above mine</span>
          </label>
        )}
        <div className="mt-6 flex flex-wrap items-center gap-2">
          {unfilled ? (
            <button type="button" className={OPEN_ACTION} onClick={() => fillIn(unfilled)}>
              <MessageCircle className="h-5 w-5" aria-hidden="true" />
              Open in WhatsApp
            </button>
          ) : (
            <a
              href={cantOpen ? undefined : `https://wa.me/${number}?text=${encodeURIComponent(outgoing)}`}
              target="_blank"
              rel="noopener noreferrer"
              aria-disabled={cantOpen}
              onClick={(event) => {
                if (cantOpen) event.preventDefault();
                else mark("opened");
              }}
              className={cn(OPEN_ACTION, cantOpen && "pointer-events-none opacity-50")}
            >
              <MessageCircle className="h-5 w-5" aria-hidden="true" />
              Open in WhatsApp
            </a>
          )}
          <button
            type="button"
            className={cn(OUTLINE_ACTION, "min-h-12 sm:px-5")}
            disabled={empty}
            onClick={() => (unfilled ? fillIn(unfilled) : copy())}
          >
            {copied === "yes" ? (
              <Check className="h-4 w-4" aria-hidden="true" />
            ) : (
              <Copy className="h-4 w-4" aria-hidden="true" />
            )}
            <span aria-live="polite">{copied === "yes" ? "Copied" : "Copy"}</span>
          </button>
          {ring && (
            <a
              href={`tel:+${number}`}
              aria-describedby="give-a-ring-why"
              className={cn(OUTLINE_ACTION, "min-h-12 w-full justify-center sm:w-auto sm:px-5")}
              data-testid="give-a-ring"
            >
              <PhoneCall className="h-4 w-4" aria-hidden="true" />
              Give {first} a ring
            </a>
          )}
        </div>
        {stopped && unfilled && (
          <p role="alert" className="mt-2 text-sm" data-testid="fill-in-first">
            Fill in <span className="font-semibold">{unfilled}</span> first.
          </p>
        )}
        {ring && (
          <p id="give-a-ring-why" className="mt-2 text-sm" data-testid="give-a-ring-why">
            {ring === "tense"
              ? `After a tense exchange, hearing each other's voice often goes better than more messages.`
              : `It's been quieter than usual with ${first}. A quick call can do more than a message.`}{" "}
            <span className="text-muted-foreground">
              An ordinary phone call: no invite, no recording, no Diadi.
            </span>
          </p>
        )}
        {copied === "failed" && (
          <p role="alert" className="mt-2 text-sm text-destructive">
            Your browser didn&apos;t let Diadi copy it. Select the message and copy it yourself.
          </p>
        )}
        {(contextQuery.isLoading || !number) && (
          <p className="mt-2 text-xs text-muted-foreground">
            {contextQuery.isLoading
              ? `Finding your chat with ${first}…`
              : `WhatsApp opens with the message written; you choose ${first}'s chat and press send.`}
          </p>
        )}
        <YouSend name={partner.name} className="mt-2" />

        <div className="mt-6 space-y-6 border-t border-border pt-6 empty:hidden">
          {analysis?.status === "reading" && (
            <p role="status" className="flex items-center gap-2 text-sm text-muted-foreground">
              <span aria-hidden="true" className="h-2 w-2 animate-pulse rounded-full bg-primary motion-reduce:animate-none" />
              Diadi is reading your chat with {first}…
            </p>
          )}
          {analysis?.read_by && (
            <p className="text-xs text-muted-foreground" data-testid="read-by">
              Your chat was read by {modelName(analysis.read_by)}.
              {!isGemma(analysis.read_by) && " Gemma hasn't read it yet."}
            </p>
          )}
          {ideas}
          <WriteIdeasList
            partner={partner}
            ideas={ideasQuery.data}
            loading={ideasQuery.isLoading && ideasQuery.fetchStatus !== "idle"}
            onUse={(opener, picked, to) => use(opener, to, { idea: picked })}
          />
          <Changes partnerId={partner.id} trying={Boolean(context?.trying)} />
        </div>
      </section>
      <WriteContextPanel
        partner={partner}
        analysis={analysis}
        context={context}
        loading={contextQuery.isLoading}
        onAbout={(goal) => {
          setAbout(goal);
          setIdea(null);
          box.current?.focus({ preventScroll: true });
        }}
      />
      </div>
    </div>
  );
}

const LEVEL_WORDS: Record<ToneLevelWord, string> = {
  strong: "Strong",
  fine: "Fine",
  needs_care: "Needs care",
};

function Level({ label, level }: { label: string; level: ToneLevel | null }) {
  if (!level) return null;
  return (
    <div className="flex flex-col gap-0.5 py-2">
      <dt className="flex items-baseline justify-between gap-3 text-sm">
        {label}
        <span
          className={cn(
            "font-semibold",
            level.level === "needs_care" ? "text-status-warning" : "text-primary",
          )}
        >
          {LEVEL_WORDS[level.level]}
        </span>
      </dt>
      <dd className="text-xs text-muted-foreground">{level.note}</dd>
    </div>
  );
}

/** Why there is nothing to start from, when there is a reason to give. With
 * things you could say further down (`others`), there is something. */
function NoIdeas({
  partner,
  analysis,
  others,
}: {
  partner: PartnerDetail;
  analysis: ChatAnalysis;
  others: boolean;
}) {
  if (analysis.drafts && !analysis.safety && !analysis.muted && !analysis.wrote_since) {
    if (others) return null;
    return (
      <p className="text-sm text-muted-foreground" data-testid="suggestions-none">
        Diadi has nothing specific to suggest from your chat with {firstNameOf(partner.name)} right
        now. Start from your own words.
      </p>
    );
  }
  return <SuggestionsState partner={partner} analysis={analysis} />;
}

/** What a suggestion is for, why, and the messages it comes from. */
function IdeaReason({
  partner,
  analysis,
  suggestion,
}: {
  partner: PartnerDetail;
  analysis: ChatAnalysis;
  suggestion: MessageSuggestion;
}) {
  return (
    <>
      <h4 className="font-serif text-lg font-semibold">
        {suggestionAction(suggestion.kind, partner.name)}
      </h4>
      <p className="mt-1 text-sm leading-relaxed">{suggestion.reason}</p>
      <Sources point={suggestion} analysis={analysis} name={partner.name} />
    </>
  );
}

/** A call, beside the suggestions that need one. */
function PlanCall({
  suggestion,
  onCall,
}: {
  suggestion: MessageSuggestion;
  onCall: (goal?: string | null) => void;
}) {
  if (!callWarranted(suggestion.kind)) return null;
  return (
    <button
      type="button"
      onClick={() => onCall(suggestion.goal ?? null)}
      className={OUTLINE_ACTION}
    >
      <Phone className="h-4 w-4" aria-hidden="true" />
      Plan the call
    </button>
  );
}

/** Messages your own could start from, each with its reason and its sources. */
function Ideas({
  partner,
  analysis,
  suggestions,
  title,
  onUse,
  onCall,
}: {
  partner: PartnerDetail;
  analysis: ChatAnalysis;
  suggestions: MessageSuggestion[];
  title: string;
  onUse: (draft: string, suggestion: MessageSuggestion, replyTo: ReplyTarget | null) => void;
  onCall: (goal?: string | null) => void;
}) {
  return (
    <div className="space-y-3">
      <h3 className="font-sans text-sm font-semibold text-muted-foreground">{title}</h3>
      <ul aria-label={title} className="space-y-3">
        {suggestions.map((suggestion) => {
          const replyTo = replyTarget(suggestion.reply_to, analysis.quotes);
          return (
            <li
              key={suggestion.id}
              data-testid="suggestion"
              className="rounded-2xl border border-border/60 p-4"
            >
              <IdeaReason partner={partner} analysis={analysis} suggestion={suggestion} />
              <blockquote className="mt-2 rounded-2xl rounded-tl-md bg-muted/60 px-4 py-3 font-serif text-base leading-snug">
                {replyTo && <ReplyQuote to={replyTo} name={partner.name} className="mb-2" />}
                {suggestion.draft}
              </blockquote>
              <div className="mt-3 flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  onClick={() => onUse(suggestion.draft, suggestion, replyTo)}
                  className={SOFT_ACTION}
                >
                  <PenLine className="h-4 w-4" aria-hidden="true" />
                  Use this
                </button>
                <PlanCall suggestion={suggestion} onCall={onCall} />
                <Dismiss partnerId={partner.id} suggestion={suggestion} />
              </div>
            </li>
          );
        })}
      </ul>
    </div>
  );
}
