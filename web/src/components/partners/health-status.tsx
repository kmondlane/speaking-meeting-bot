"use client";

import { ArrowDownRight, ArrowRight, ArrowUpRight, CircleHelp } from "lucide-react";
import { cn } from "@/lib/utils";
import { NoteNotRight, SetAsideReason, UncountReason } from "./not-right";
import type {
  HealthQuote,
  HealthReason,
  HealthStatus,
  HealthTrend,
  RelationshipHealth,
} from "@/lib/api/types";

const STATUS_STYLES: Record<HealthStatus, { dot: string; chip: string }> = {
  flourishing: {
    dot: "bg-status-flourishing",
    chip: "bg-status-flourishing/10 text-status-flourishing",
  },
  steady: { dot: "bg-status-active", chip: "bg-status-active/10 text-status-active" },
  needs_care: { dot: "bg-status-warning", chip: "bg-status-warning/10 text-status-warning" },
  strained: { dot: "bg-status-error", chip: "bg-status-error/10 text-status-error" },
  too_early: { dot: "bg-muted-foreground", chip: "bg-muted text-muted-foreground" },
  // First of all, and calm: it stands out by being solid, never by being red.
  not_shown: { dot: "bg-secondary-foreground", chip: "bg-secondary text-secondary-foreground" },
};

const TREND_TEXT: Record<HealthTrend, string> = {
  improving: "Getting better",
  stable: "Holding steady",
  declining: "Getting harder",
  not_enough_data: "",
};

function TrendIcon({ trend }: { trend: HealthTrend }) {
  const className = "h-4 w-4";
  if (trend === "improving") return <ArrowUpRight className={className} aria-hidden="true" />;
  if (trend === "declining") return <ArrowDownRight className={className} aria-hidden="true" />;
  if (trend === "stable") return <ArrowRight className={className} aria-hidden="true" />;
  return <CircleHelp className={className} aria-hidden="true" />;
}

/** The pair's status as a coloured chip, with the trend when there is one. */
export function HealthBadge({ health, className }: { health: RelationshipHealth; className?: string }) {
  const style = STATUS_STYLES[health.status];
  const trend = TREND_TEXT[health.trend];
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-medium",
        style.chip,
        className,
      )}
    >
      <span className={cn("h-2 w-2 rounded-full", style.dot)} aria-hidden="true" />
      {health.label}
      {trend && (
        <span className="inline-flex items-center gap-0.5">
          <TrendIcon trend={health.trend} />
          <span className="sr-only">, </span>
          {trend}
        </span>
      )}
    </span>
  );
}

const TONE_STYLES: Record<HealthReason["tone"], string> = {
  concern: "border-status-warning/40",
  positive: "border-status-active/40",
  info: "border-border",
};

function quoteDay(iso: string): string {
  return new Date(iso).toLocaleDateString(undefined, { day: "numeric", month: "short" });
}

/** Why things stand as they do, one plain sentence per sign. With `quotes`,
 * each sentence shows the messages it rests on, so it can be checked. With
 * `partnerId` (your own page for someone, never where Diadi gives no status)
 * each can be marked as not looking right. */
export function HealthReasons({
  reasons,
  quotes,
  name,
  partnerId,
  setAside = [],
}: {
  reasons: HealthReason[];
  quotes?: Record<string, HealthQuote>;
  name?: string;
  partnerId?: string;
  setAside?: { id: string; message: string }[];
}) {
  const away = partnerId ? setAside : [];
  if (reasons.length === 0 && away.length === 0) return null;
  return (
    <ul className="space-y-3">
      {reasons.map((reason) => {
        const cited = (reason.cites ?? [])
          .map((id) => quotes?.[id])
          .filter((quote): quote is HealthQuote => Boolean(quote))
          .slice(0, 2);
        return (
          <li
            key={reason.id || `${reason.signal}-${reason.message}`}
            className={cn("border-l-2 pl-3 text-sm", TONE_STYLES[reason.tone])}
          >
            {reason.message}
            {cited.map((quote) => (
              <span
                key={quote.sent_at + quote.text}
                className="mt-1 block text-xs leading-relaxed text-muted-foreground"
              >
                {quote.from_me ? "You" : (name ?? "They")}, {quoteDay(quote.sent_at)}:{" "}
                <q>{quote.text}</q>
              </span>
            ))}
            {partnerId &&
              reason.id &&
              (reason.counts ? (
                <UncountReason partnerId={partnerId} itemId={reason.id} about={reason.message} />
              ) : (
                <NoteNotRight
                  partnerId={partnerId}
                  itemId={reason.id}
                  noted={Boolean(reason.noted)}
                  about={reason.message}
                />
              ))}
          </li>
        );
      })}
      {partnerId &&
        away.map((item) => (
          <SetAsideReason
            key={item.id}
            partnerId={partnerId}
            itemId={item.id}
            message={item.message}
          />
        ))}
    </ul>
  );
}

/** Whether there is a status here the person can say doesn't look right:
 * their own, and never where Diadi gives none. */
export function canDispute(health: RelationshipHealth): boolean {
  return (
    Boolean(health.private) && health.status !== "not_shown" && health.status !== "too_early"
  );
}
