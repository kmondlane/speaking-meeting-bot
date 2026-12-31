"use client";

import type { UseMutationResult } from "@tanstack/react-query";
import { PenLine, Phone } from "lucide-react";
import { Sources } from "@/components/partners/analysis";
import { ReplyQuote, replyTarget, type ReplyTarget } from "@/components/write/reply";
import { SOFT_ACTION, TEXT_ACTION } from "@/components/write/styles";
import { firstNameOf } from "@/components/write/suggestions";
import { parseError } from "@/lib/api";
import type { MessageDrafts } from "@/lib/api/types";
import { cn } from "@/lib/utils";

export const NO_MODEL = "Diadi can't write suggestions on this server right now.";
export const FAILED = "Diadi couldn't do that just now. Try again in a moment.";

/** Messages Diadi drafted from your words, under them. What you asked isn't kept. */
export function Drafts({
  partner,
  draft,
  keptChanges = false,
  onUse,
  onCall,
}: {
  partner: { id: string; name: string };
  draft: UseMutationResult<MessageDrafts, Error, string>;
  /** The one you use is kept beside what you make of it (components/write/changes.tsx). */
  keptChanges?: boolean;
  onUse: (draft: string, replyTo: ReplyTarget | null) => void;
  onCall: (goal?: string | null) => void;
}) {
  const first = firstNameOf(partner.name);
  const result = draft.data;
  return (
    <>
      {draft.isError && (
        <p role="alert" className="mt-3 text-sm text-destructive">
          {parseError(draft.error).message}
        </p>
      )}
      {result && (result.status === "no_model" || result.status === "failed") && (
        <p role="status" className="mt-3 text-sm text-muted-foreground">
          {result.status === "no_model" ? NO_MODEL : FAILED}
        </p>
      )}
      {result?.status === "help" && (
        <p className="mt-3 rounded-2xl bg-muted/60 px-4 py-3 text-sm" data-testid="draft-help">
          This sounds hard, and it isn&apos;t something Diadi should draft a message for. If you
          ever feel unsafe with someone, talk to a person you trust or a local support line. Diadi
          is not a crisis service.
        </p>
      )}
      {result?.status === "ready" && (
        <div className="mt-4 space-y-3" data-testid="drafts">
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
              Diadi had nothing to suggest for that. Try saying a little more.
            </p>
          )}
          {result.drafts.map((item) => {
            const replyTo = replyTarget(item.reply_to, result.quotes);
            return (
              <div key={item.text} className="rounded-2xl border border-border/60 p-4">
                {replyTo && <ReplyQuote to={replyTo} name={partner.name} className="mb-2" />}
                <p className="font-serif text-base leading-snug">{item.text}</p>
                <p className="mt-1 text-sm text-muted-foreground">{item.why}</p>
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
          <p className="text-xs text-muted-foreground">
            {keptChanges
              ? "What you ask isn't kept. A message you use is, beside what you change in it, until you delete it."
              : "Nothing you asked here is kept."}
          </p>
        </div>
      )}
    </>
  );
}
