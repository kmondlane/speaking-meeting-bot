"use client";

import * as React from "react";
import type { UseMutationResult } from "@tanstack/react-query";
import { PenLine, Phone, Sparkles } from "lucide-react";
import { Sources } from "@/components/partners/analysis";
import { ReplyQuote, replyTarget, type ReplyTarget } from "@/components/write/reply";
import { SOFT_ACTION, TEXT_ACTION } from "@/components/write/styles";
import { firstNameOf } from "@/components/write/suggestions";
import { parseError } from "@/lib/api";
import type { MessageDrafts } from "@/lib/api/types";
import { cn } from "@/lib/utils";

export const NO_MODEL = "Diadi can't write suggestions on this server right now.";
export const FAILED = "Diadi couldn't do that just now. Try again in a moment.";

/** More of them under those there are already, none twice. */
export function withMore<T extends MessageDrafts>(before: T, more: T): T {
  const seen = new Set(before.drafts.map((item) => item.text));
  return {
    ...before,
    drafts: [...before.drafts, ...more.drafts.filter((item) => !seen.has(item.text))],
    quotes: { ...before.quotes, ...more.quotes },
  };
}

/** Messages Diadi drafted from your words, under them. What you asked isn't kept. */
export function Drafts({
  partner,
  draft,
  offered,
  onMore,
  keptChanges = false,
  onUse,
  onCall,
}: {
  partner: { id: string; name: string };
  draft: Pick<UseMutationResult<MessageDrafts, Error, unknown>, "data" | "isError" | "error" | "isPending">;
  /** All there is to choose from, with those asked for since; without it, the latest answer. */
  offered?: MessageDrafts | null;
  /** Asks for others. Left out when what is in the box is no longer what they were for. */
  onMore?: () => void;
  /** The one you use is kept beside what you make of it (components/write/changes.tsx). */
  keptChanges?: boolean;
  onUse: (draft: string, replyTo: ReplyTarget | null) => void;
  onCall: (goal?: string | null) => void;
}) {
  const first = firstNameOf(partner.name);
  const latest = draft.data;
  const result = offered === undefined ? latest : offered;
  const count = offered?.drafts.length ?? 0;
  // The first of those asked for since comes into view, wherever it was asked.
  const list = React.useRef<HTMLDivElement>(null);
  const before = React.useRef(0);
  React.useEffect(() => {
    const from = before.current;
    before.current = count;
    if (from === 0 || count <= from) return;
    const still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    list.current
      ?.querySelectorAll("[data-testid=draft]")
      [from]?.scrollIntoView({ block: "nearest", behavior: still ? "auto" : "smooth" });
  }, [count]);
  const noneNew =
    Boolean(offered) && !draft.isPending && latest?.status === "ready" && latest !== offered && latest.drafts.length === 0;
  return (
    <>
      {latest?.status === "help" && (
        <p className="mt-3 rounded-2xl bg-muted/60 px-4 py-3 text-sm" data-testid="draft-help">
          This sounds hard, and it isn&apos;t something Diadi should draft a message for. If you
          ever feel unsafe with someone, talk to a person you trust or a local support line. Diadi
          is not a crisis service.
        </p>
      )}
      {result?.status === "ready" && (
        <div ref={list} className="mt-4 space-y-3" data-testid="drafts">
          {result.live && (
            <div className="rounded-2xl bg-muted/60 px-4 py-3 text-sm">
              <p className="font-semibold">This one goes better out loud.</p>
              <p className="mt-0.5">{result.live.reason}</p>
              <button
                type="button"
                onClick={() => onCall(result.live?.goal)}
                className={TEXT_ACTION}
              >
                <Phone className="h-4 w-4" aria-hidden="true" />
                Plan a call with {first}
              </button>
            </div>
          )}
          {result.missing && (
            <div className="rounded-2xl bg-muted/60 px-4 py-3 text-sm" data-testid="draft-missing">
              {!result.unsure && (
                <p className="mb-1">
                  {result.uses_chat
                    ? `Diadi didn't find enough in your chat with ${first} to make this personal.`
                    : `Diadi has no chat with ${first} to go on, so it can't make this personal yet.`}
                </p>
              )}
              <p className="font-semibold">{result.missing}</p>
              <p className="mt-1 text-muted-foreground">Add it to your message above and ask again.</p>
            </div>
          )}
          {result.drafts.length === 0 && !result.live && !result.missing && (
            <p className="text-sm text-muted-foreground">
              {result.as_it_is
                ? "Diadi would send yours as it is."
                : "Diadi had nothing to suggest for that. Try saying a little more."}
            </p>
          )}
          {result.drafts.map((item) => {
            const replyTo = replyTarget(item.reply_to, result.quotes);
            return (
              <div key={item.text} data-testid="draft" className="rounded-2xl border border-border/60 p-4">
                {replyTo && <ReplyQuote to={replyTo} name={partner.name} className="mb-2" />}
                <p className="whitespace-pre-line font-serif text-base leading-snug [overflow-wrap:anywhere]">
                  {item.text}
                </p>
                {item.why && <p className="mt-1 text-sm text-muted-foreground">{item.why}</p>}
                <Sources point={item} analysis={result} name={partner.name} />
                <button
                  type="button"
                  onClick={() => onUse(item.text, replyTo)}
                  className={cn(SOFT_ACTION, "mt-2")}
                >
                  <PenLine className="h-4 w-4" aria-hidden="true" />
                  Use this
                </button>
              </div>
            );
          })}
          {onMore && result.drafts.length > 0 && (
            <button type="button" onClick={onMore} disabled={draft.isPending} className={SOFT_ACTION}>
              <Sparkles className="h-4 w-4" aria-hidden="true" />
              {draft.isPending ? "Finding more…" : "More options"}
            </button>
          )}
          {noneNew && (
            <p role="status" className="text-sm text-muted-foreground">
              Diadi has no others for this one.
            </p>
          )}
          <p className="text-xs text-muted-foreground">
            {keptChanges
              ? "What you ask isn't kept. A message you use is, beside what you change in it, until you delete it."
              : "Nothing you asked here is kept."}
          </p>
        </div>
      )}
      {draft.isError && (
        <p role="alert" className="mt-3 text-sm text-destructive">
          {parseError(draft.error).message}
        </p>
      )}
      {latest && (latest.status === "no_model" || latest.status === "failed") && (
        <p role="status" className="mt-3 text-sm text-muted-foreground">
          {latest.status === "no_model" ? NO_MODEL : FAILED}
        </p>
      )}
    </>
  );
}
