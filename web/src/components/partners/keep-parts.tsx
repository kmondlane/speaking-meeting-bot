"use client";

import * as React from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { hideKeepInMind, parseError } from "@/lib/api";
import type { ChatAnalysis } from "@/lib/api/types";

/** The small parts everything under Keep in mind is made of. */

export const ICON_BUTTON =
  "flex h-11 w-11 shrink-0 items-center justify-center rounded-full text-muted-foreground transition-colors hover:bg-muted hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-60";
export const TEXT_BUTTON =
  "inline-flex min-h-11 items-center rounded-sm text-sm font-semibold text-secondary underline-offset-4 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-60";

/** Something just put away, so a slip can be undone. */
export interface Away {
  id: string;
  words: string;
}

function day(iso: string): string {
  const when = new Date(iso);
  const thisYear = when.getFullYear() === new Date().getFullYear();
  return when.toLocaleDateString(undefined, {
    day: "numeric",
    month: "short",
    ...(thisYear ? {} : { year: "numeric" }),
  });
}

/**
 * The messages a point rests on: the best one in view, any others a tap away.
 * Nothing Diadi says here asks to be taken on trust.
 */
export function Evidence({ cites, analysis, name }: { cites: string[]; analysis: ChatAnalysis; name: string }) {
  const [all, setAll] = React.useState(false);
  const quotes = cites
    .flatMap((id) => {
      const quote = analysis.quotes[id];
      return quote ? [{ id, ...quote }] : [];
    })
    // Theirs before yours, then the latest first.
    .sort((a, b) => Number(a.from_me) - Number(b.from_me) || b.sent_at.localeCompare(a.sent_at));
  if (quotes.length === 0) return null;
  const more = quotes.length - 1;
  return (
    <div className="mt-1.5 text-sm text-muted-foreground">
      <ul aria-label="Where this comes from" className="space-y-1.5">
        {(all ? quotes : quotes.slice(0, 1)).map((quote) => (
          <li key={quote.id} className="max-w-[65ch] leading-relaxed [overflow-wrap:anywhere]">
            &ldquo;{quote.text}&rdquo;{" "}
            <span className="whitespace-nowrap font-semibold">
              {quote.from_me ? "You" : name}, <time dateTime={quote.sent_at}>{day(quote.sent_at)}</time>
            </span>
          </li>
        ))}
      </ul>
      {more > 0 && (
        <button type="button" aria-expanded={all} onClick={() => setAll((v) => !v)} className={TEXT_BUTTON}>
          {all ? "Show one message" : `${more} more ${more === 1 ? "message" : "messages"}`}
        </button>
      )}
    </div>
  );
}

export function PutAway({
  partnerId,
  id,
  words,
  onAway,
}: {
  partnerId: string;
  id: string;
  words: string;
  onAway: (away: Away) => void;
}) {
  const queryClient = useQueryClient();
  const hide = useMutation({
    mutationFn: () => hideKeepInMind(partnerId, id),
    onSuccess: () => {
      onAway({ id, words });
      return queryClient.invalidateQueries({ queryKey: ["analysis", partnerId] });
    },
  });
  return (
    <div className="-mr-2.5 -mt-2.5 flex shrink-0 flex-col items-end">
      <button
        type="button"
        aria-label={`Put away: ${words}`}
        title="Put away"
        disabled={hide.isPending}
        onClick={() => hide.mutate()}
        className={ICON_BUTTON}
      >
        <X className="h-4 w-4" aria-hidden="true" />
      </button>
      {hide.error && (
        <p role="alert" className="max-w-40 text-right text-sm text-destructive">
          {parseError(hide.error).message}
        </p>
      )}
    </div>
  );
}

export function ShowAll({
  all,
  total,
  shown,
  onToggle,
}: {
  all: boolean;
  total: number;
  shown: number;
  onToggle: () => void;
}) {
  if (total <= shown) return null;
  return (
    <Button type="button" variant="ghost" size="sm" className="-ml-3 min-h-11" aria-expanded={all} onClick={onToggle}>
      {all ? "Show fewer" : `Show all ${total}`}
    </Button>
  );
}
