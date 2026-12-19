"use client";

import * as React from "react";
import { Button } from "@/components/ui/button";
import type { ChatAnalysis, GettingOnPoint, PartnerDetail } from "@/lib/api/types";

const SHOWN = 4;
// Too few messages from them, or too even a spread, and the time of day says nothing.
const MIN_MESSAGES = 20;
const MOSTLY = 0.5;

const KINDS: Record<GettingOnPoint["kind"], string> = {
  careful: "Take care with",
  works: "Goes down well",
  reach: "Staying in touch",
  open: "Still open",
};
const ORDER = Object.keys(KINDS) as GettingOnPoint["kind"][];

const TIMES = [
  { words: "in the morning", from: 6, to: 12 },
  { words: "in the afternoon", from: 12, to: 18 },
  { words: "in the evening", from: 18, to: 24 },
  { words: "late at night", from: 0, to: 6 },
];

/** When most of their messages come, by the reader's own clock; null when
 * there are too few, or no one time stands out. Counted, not a model's guess. */
export function usualTime(hours: number[] | undefined): string | null {
  const total = (hours ?? []).reduce((sum, n) => sum + n, 0);
  if (!hours || hours.length !== 24 || total < MIN_MESSAGES) return null;
  const behind = new Date().getTimezoneOffset() / 60;
  for (const { words, from, to } of TIMES) {
    const inTime = hours.reduce((sum, n, utc) => {
      const local = (utc - behind + 24) % 24;
      return local >= from && local < to ? sum + n : sum;
    }, 0);
    if (inTime / total > MOSTLY) return words;
  }
  return null;
}

/**
 * What can help you get on with someone, from your chat: what went down well,
 * what bothered them, how they like to be in touch, what was left open. Each
 * opens onto its messages and can be put away (`row`). With it, when they
 * usually write, counted from the messages.
 */
export function GettingOn({
  partner,
  analysis,
  row,
}: {
  partner: PartnerDetail;
  analysis: ChatAnalysis;
  row: (point: GettingOnPoint, label: string) => React.ReactNode;
}) {
  const [all, setAll] = React.useState(false);
  const points = [...analysis.getting_on].sort((a, b) => ORDER.indexOf(a.kind) - ORDER.indexOf(b.kind));
  const time = analysis.safety ? null : usualTime(analysis.counts?.their_hours);
  if (points.length === 0 && !time) return null;
  const shown = all ? points : points.slice(0, SHOWN);
  return (
    <div className="mt-4">
      <h3 className="text-xs font-semibold text-muted-foreground">Getting on with {partner.name}</h3>
      {time && (
        <p className="mt-2 text-sm" data-testid="usual-time">
          Most of {partner.name}&apos;s messages come {time}.{" "}
          <span className="text-muted-foreground">Counted from your chat.</span>
        </p>
      )}
      {points.length > 0 && (
        <ul className="divide-y divide-border/60" aria-label={`Getting on with ${partner.name}`}>
          {shown.map((point) => row(point, KINDS[point.kind]))}
        </ul>
      )}
      {points.length > SHOWN && (
        <Button
          type="button"
          variant="ghost"
          size="sm"
          className="min-h-11"
          aria-expanded={all}
          onClick={() => setAll((v) => !v)}
        >
          {all ? "Show fewer" : `Show all ${points.length}`}
        </Button>
      )}
    </div>
  );
}
