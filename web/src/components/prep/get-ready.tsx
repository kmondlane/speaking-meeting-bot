"use client";

import * as React from "react";
import Link from "next/link";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, ArrowRight, Copy, Lightbulb, Lock, MessageSquareQuote, PenLine, Theater, TriangleAlert } from "lucide-react";
import {
  checkTone,
  getOpeningLines,
  getPrepNote,
  getTalkFriction,
  parseError,
  savePrepNote,
} from "@/lib/api";
import type { TalkFriction, TalkOpeners, ToneCheck, ToneLevel, ToneLevelWord } from "@/lib/api/types";
import { Sources } from "@/components/partners/analysis";
import { SafetyQuestion } from "@/components/safety/safety-question";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { cn } from "@/lib/utils";

/**
 * Getting ready for a talk, after the Stitch screens "Predicted Friction
 * Points" and "Strategic Advice" (session_setup_identity_11, _12), "Draft
 * Opener Workshop" (_7) and "Mindful Message Drafting/Review" (_2, _4).
 *
 * Left out of the designs: friction probabilities and tone bars (Diadi uses
 * words, never scores), "Enter Practice Mode" (rehearsal is its own group),
 * and "Send Mindfully": Diadi has no way to send a message to the other
 * person, so a draft is kept in your private notes or copied instead.
 */

type Tab = "friction" | "openers" | "draft";

const TABS: { id: Tab; label: string }[] = [
  { id: "friction", label: "Where it could get hard" },
  { id: "openers", label: "Opening lines" },
  { id: "draft", label: "Draft and check" },
];

const LEVEL_WORDS: Record<ToneLevelWord, string> = {
  strong: "Strong",
  fine: "Fine",
  needs_care: "Needs care",
};

const NO_MODEL = "Diadi can't write suggestions on this server right now.";
const FAILED = "Diadi couldn't do that just now. Try again in a moment.";

function Unavailable({ status }: { status: "no_model" | "failed" }) {
  return (
    <p role="status" className="rounded-2xl bg-muted/60 px-4 py-3 text-sm text-muted-foreground">
      {status === "no_model" ? NO_MODEL : FAILED}
    </p>
  );
}

/** Add text to the end of your private notes for this talk. */
function useAddToNotes(talkId: string, inviteToken?: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (text: string) => {
      const current = (await getPrepNote(talkId, inviteToken)).text.trim();
      return savePrepNote(talkId, current ? `${current}\n\n${text}` : text, inviteToken);
    },
    onSuccess: (saved) => queryClient.setQueryData(["prep-note", talkId], saved),
  });
}

export function GetReady({
  talkId,
  goal,
  otherName,
  inviteToken,
  backHref,
}: {
  talkId: string;
  goal: string;
  otherName: string;
  inviteToken?: string;
  backHref: string;
}) {
  const [tab, setTab] = React.useState<Tab>("friction");
  const tabId = React.useId();

  return (
    <div className="page page-default">
      <Link
        href={backHref}
        className="inline-flex min-h-11 items-center gap-2 text-sm text-muted-foreground hover:text-foreground"
      >
        <ArrowLeft className="h-4 w-4" aria-hidden="true" />
        Back to the call
      </Link>
      <h1 className="mt-2 font-serif text-3xl font-bold tracking-tight">Get ready</h1>
      <p className="mt-1 text-muted-foreground">
        For your call with {otherName}: <span className="text-foreground">{goal}</span>
      </p>
      <p className="mt-3 flex items-start gap-2 text-sm text-muted-foreground">
        <Lock className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
        Only you see this. Nothing here reaches {otherName} or the facilitator, and Diadi doesn&apos;t
        keep it unless you add it to your private notes.
      </p>

      <SafetyQuestion
        className="mt-2"
        otherSees={
          inviteToken
            ? `${otherName} can't see this question or your answer. They can tell if you don't join the call.`
            : `${otherName} can't see this question or your answer. They can tell if the call doesn't happen.`
        }
      />

      <Link
        href={
          inviteToken
            ? `/invite/${encodeURIComponent(inviteToken)}/rehearse`
            : `/talks/${encodeURIComponent(talkId)}/rehearse`
        }
        className="mt-5 flex min-h-14 items-center gap-3 rounded-3xl bg-[#1d1f21] px-5 py-4 text-white shadow-sm hover:bg-[#2a2d30] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
      >
        <Theater className="h-6 w-6 shrink-0" aria-hidden="true" />
        <span className="flex-1">
          <span className="block font-semibold">Rehearse with Diadi</span>
          <span className="block text-xs text-white/70">Diadi plays {otherName} so you can practise. A rehearsal, not {otherName}.</span>
        </span>
        <ArrowRight className="h-5 w-5 shrink-0" aria-hidden="true" />
      </Link>

      <div role="tablist" aria-label="Get ready" className="mt-6 flex gap-2 overflow-x-auto">
        {TABS.map((t) => (
          <button
            key={t.id}
            id={`${tabId}-${t.id}`}
            type="button"
            role="tab"
            aria-selected={tab === t.id}
            aria-controls={`${tabId}-${t.id}-panel`}
            onClick={() => setTab(t.id)}
            className={cn(
              "min-h-11 shrink-0 rounded-full px-4 text-sm font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
              tab === t.id ? "bg-primary text-primary-foreground" : "bg-muted text-muted-foreground hover:text-foreground",
            )}
          >
            {t.label}
          </button>
        ))}
      </div>

      {TABS.map((t) => (
        <div
          key={t.id}
          id={`${tabId}-${t.id}-panel`}
          role="tabpanel"
          aria-labelledby={`${tabId}-${t.id}`}
          hidden={tab !== t.id}
          className="mt-6"
        >
          {t.id === "friction" && <Friction talkId={talkId} otherName={otherName} inviteToken={inviteToken} />}
          {t.id === "openers" && <Openers talkId={talkId} inviteToken={inviteToken} />}
          {t.id === "draft" && <Draft talkId={talkId} otherName={otherName} inviteToken={inviteToken} />}
        </div>
      ))}
    </div>
  );
}

function Friction({ talkId, otherName, inviteToken }: { talkId: string; otherName: string; inviteToken?: string }) {
  const ask = useMutation({ mutationFn: () => getTalkFriction(talkId, inviteToken) });
  const result: TalkFriction | undefined = ask.data;

  return (
    <section aria-label="Where it could get hard" className="space-y-4">
      <p className="text-sm text-muted-foreground">
        Diadi looks at your goal and private notes, and at your WhatsApp chat with {otherName} if you
        brought them in, for the places this call could get stuck and something you could say there.
      </p>
      <Button type="button" onClick={() => ask.mutate()} disabled={ask.isPending}>
        {ask.isPending ? "Looking…" : result ? "Look again" : "Look for where it could get hard"}
      </Button>
      {ask.isError && (
        <p role="alert" className="text-sm text-destructive">
          {parseError(ask.error).message}
        </p>
      )}
      {result && result.status !== "ready" && <Unavailable status={result.status} />}
      {result?.status === "ready" && (
        <>
          <p className="text-sm text-muted-foreground" data-testid="friction-basis">
            {result.uses_chat
              ? `From your goal, your notes and your last ${result.messages_read} WhatsApp messages with ${otherName}.`
              : `From your goal and your notes only. ${otherName}'s own words aren't part of this.`}
          </p>
          {result.points.length === 0 && (
            <p className="text-sm text-muted-foreground">There wasn&apos;t enough to go on. Add to your notes and look again.</p>
          )}
          {result.points.map((point) => (
            <article
              key={point.title}
              aria-label={point.title}
              className="rounded-3xl border-l-4 border-amber-500 bg-card p-5 shadow-sm"
            >
              <h3 className="flex items-start justify-between gap-3 font-serif text-xl font-bold">
                {point.title}
                <TriangleAlert className="h-5 w-5 shrink-0 text-amber-600" aria-hidden="true" />
              </h3>
              <p className="mt-2 text-sm text-muted-foreground">{point.text}</p>
              <div className="mt-4 rounded-2xl bg-amber-50 px-4 py-3 dark:bg-amber-950/30">
                <span className="block text-xs font-bold uppercase tracking-widest text-amber-700 dark:text-amber-400">
                  Try saying
                </span>
                <span className="mt-1 block text-sm font-medium">&ldquo;{point.try_saying}&rdquo;</span>
              </div>
              <Sources point={point} analysis={result} name={otherName} className="mt-2" />
            </article>
          ))}
          {result.uses_chat && result.motivators.length > 0 && (
            <CitedList title={`What matters to ${otherName}`} items={result.motivators} result={result} name={otherName} />
          )}
          {result.uses_chat && result.watch_for.length > 0 && (
            <CitedList title="Patterns to notice" items={result.watch_for} result={result} name={otherName} />
          )}
        </>
      )}
    </section>
  );
}

function CitedList({
  title,
  items,
  result,
  name,
}: {
  title: string;
  items: { text: string; cites: string[] }[];
  result: TalkFriction;
  name: string;
}) {
  return (
    <section aria-label={title} className="rounded-3xl bg-card p-5 shadow-sm">
      <h3 className="flex items-center gap-2 text-sm font-bold uppercase tracking-widest text-primary">
        <Lightbulb className="h-4 w-4" aria-hidden="true" />
        {title}
      </h3>
      <ul className="mt-3 space-y-3">
        {items.map((item) => (
          <li key={item.text} className="text-sm">
            {item.text}
            <Sources point={item} analysis={result} name={name} />
          </li>
        ))}
      </ul>
    </section>
  );
}

const NUDGES = ["Warmer", "Shorter", "More direct"];

function Openers({ talkId, inviteToken }: { talkId: string; inviteToken?: string }) {
  const [instruction, setInstruction] = React.useState("");
  const [added, setAdded] = React.useState<string | null>(null);
  const ask = useMutation({
    mutationFn: (vars: { instruction?: string; previous?: string[] }) =>
      getOpeningLines(talkId, { inviteToken, ...vars }),
  });
  const addToNotes = useAddToNotes(talkId, inviteToken);
  const result: TalkOpeners | undefined = ask.data;
  const lines = result?.status === "ready" ? result.lines : [];

  const refine = (text: string) => {
    if (!text.trim()) return;
    ask.mutate({ instruction: text.trim(), previous: lines.map((l) => l.text) });
  };

  return (
    <section aria-label="Opening lines" className="space-y-4">
      <p className="text-sm text-muted-foreground">
        The first words set the tone. Diadi suggests three ways to open, from your goal and your notes.
      </p>
      <Button type="button" onClick={() => ask.mutate({})} disabled={ask.isPending}>
        {ask.isPending ? "Writing…" : lines.length ? "Suggest others" : "Suggest opening lines"}
      </Button>
      {ask.isError && (
        <p role="alert" className="text-sm text-destructive">
          {parseError(ask.error).message}
        </p>
      )}
      {result && result.status !== "ready" && <Unavailable status={result.status} />}
      {lines.length > 0 && (
        <>
          <ul aria-label="Suggested opening lines" className="space-y-3">
            {lines.map((line) => (
              <li key={line.text} className="rounded-3xl bg-card p-5 shadow-sm">
                <span className="text-xs font-bold uppercase tracking-widest text-primary">{line.why}</span>
                <p className="mt-2 font-serif text-lg">&ldquo;{line.text}&rdquo;</p>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  className="mt-3"
                  disabled={addToNotes.isPending}
                  onClick={() =>
                    addToNotes.mutate(`Opening line: "${line.text}"`, { onSuccess: () => setAdded(line.text) })
                  }
                >
                  {added === line.text ? "Added to your notes" : "Add to my notes"}
                </Button>
              </li>
            ))}
          </ul>
          <div className="rounded-3xl bg-muted/50 p-5">
            <Label htmlFor="opener-nudge">Make them…</Label>
            <div className="mt-2 flex flex-wrap gap-2">
              {NUDGES.map((nudge) => (
                <Button
                  key={nudge}
                  type="button"
                  variant="secondary"
                  size="sm"
                  disabled={ask.isPending}
                  onClick={() => refine(nudge.toLowerCase())}
                >
                  {nudge}
                </Button>
              ))}
            </div>
            <div className="mt-3 flex gap-2">
              <input
                id="opener-nudge"
                value={instruction}
                maxLength={200}
                placeholder="e.g. lighter, about the kids"
                onChange={(e) => setInstruction(e.target.value)}
                className="min-h-11 flex-1 rounded-md border border-input bg-background px-3 text-sm"
              />
              <Button type="button" disabled={ask.isPending || !instruction.trim()} onClick={() => refine(instruction)}>
                Refine
              </Button>
            </div>
          </div>
        </>
      )}
      {addToNotes.isError && (
        <p role="alert" className="text-sm text-destructive">
          {parseError(addToNotes.error).message}
        </p>
      )}
    </section>
  );
}

function Level({ label, level }: { label: string; level: ToneLevel | null }) {
  if (!level) return null;
  return (
    <div className="flex flex-col gap-0.5 py-2">
      <dt className="flex items-baseline justify-between gap-3 text-sm">
        {label}
        <span
          className={cn(
            "font-semibold",
            level.level === "needs_care" ? "text-amber-700 dark:text-amber-400" : "text-primary",
          )}
        >
          {LEVEL_WORDS[level.level]}
        </span>
      </dt>
      <dd className="text-xs text-muted-foreground">{level.note}</dd>
    </div>
  );
}

function Draft({ talkId, otherName, inviteToken }: { talkId: string; otherName: string; inviteToken?: string }) {
  const [draft, setDraft] = React.useState("");
  const [kept, setKept] = React.useState(false);
  const [copied, setCopied] = React.useState(false);
  const check = useMutation({ mutationFn: (text: string) => checkTone(talkId, text, inviteToken) });
  const addToNotes = useAddToNotes(talkId, inviteToken);
  const result: ToneCheck | undefined = check.data;

  const edit = (text: string) => {
    setDraft(text);
    setKept(false);
    setCopied(false);
  };

  const applyChange = () => {
    const change = result?.refinement;
    if (!change) return;
    const quote = change.quote.replace(/^["'“”.…\s]+|["'“”.…\s]+$/g, "");
    const text = draft.includes(quote) ? draft : draft.split(/\s+/).join(" ");
    edit(text.replace(quote, change.instead));
    check.reset();
  };

  return (
    <section aria-label="Draft and check" className="space-y-4">
      <p className="text-sm text-muted-foreground">
        Write what you want to say to {otherName}, then see how it might land. Only you see it.
      </p>
      <div className="space-y-2">
        <Label htmlFor="coach-draft">What you want to say</Label>
        <Textarea
          id="coach-draft"
          rows={5}
          maxLength={2000}
          value={draft}
          onChange={(e) => edit(e.target.value)}
          className="font-serif text-lg"
        />
      </div>
      <div className="flex flex-wrap gap-2">
        <Button type="button" onClick={() => check.mutate(draft)} disabled={!draft.trim() || check.isPending}>
          <PenLine className="mr-2 h-4 w-4" aria-hidden="true" />
          {check.isPending ? "Checking…" : "Check how it might land"}
        </Button>
        <Button
          type="button"
          variant="outline"
          disabled={!draft.trim() || addToNotes.isPending}
          onClick={() => addToNotes.mutate(`What I want to say: "${draft.trim()}"`, { onSuccess: () => setKept(true) })}
        >
          {kept ? "Kept in your notes" : "Keep in my private notes"}
        </Button>
        <Button
          type="button"
          variant="ghost"
          disabled={!draft.trim()}
          onClick={() => navigator.clipboard?.writeText(draft).then(() => setCopied(true), () => undefined)}
        >
          <Copy className="mr-2 h-4 w-4" aria-hidden="true" />
          {copied ? "Copied" : "Copy"}
        </Button>
      </div>
      {(check.isError || addToNotes.isError) && (
        <p role="alert" className="text-sm text-destructive">
          {parseError(check.error ?? addToNotes.error).message}
        </p>
      )}
      {result && result.status !== "ready" && <Unavailable status={result.status} />}
      {result?.status === "ready" && (
        <>
          <section aria-label="How it might land" className="rounded-3xl bg-card p-5 shadow-sm">
            <h3 className="text-sm font-bold uppercase tracking-widest">How it might land</h3>
            <dl className="mt-2 divide-y divide-border">
              <Level label="Clarity" level={result.clarity} />
              <Level label="Directness" level={result.directness} />
              <Level label="Warmth" level={result.warmth} />
            </dl>
          </section>
          {result.refinement && (
            <section aria-label="A suggested change" className="rounded-3xl border bg-muted/40 p-5">
              <h3 className="flex items-center gap-2 text-sm font-bold uppercase tracking-widest text-secondary">
                <MessageSquareQuote className="h-4 w-4" aria-hidden="true" />
                A suggested change
              </h3>
              <p className="mt-2 text-sm text-muted-foreground">{result.refinement.why}</p>
              <p className="mt-3 border-l-2 border-destructive/60 pl-3 text-sm text-muted-foreground line-through">
                &ldquo;{result.refinement.quote}&rdquo;
              </p>
              <p className="mt-2 border-l-2 border-primary pl-3 text-sm">&ldquo;{result.refinement.instead}&rdquo;</p>
              <Button type="button" size="sm" className="mt-3" onClick={applyChange}>
                Use this change
              </Button>
            </section>
          )}
        </>
      )}
    </section>
  );
}
