"use client";

import * as React from "react";
import { ArrowDownRight, ArrowRight, ArrowUpRight, CircleHelp } from "lucide-react";
import { cn } from "@/lib/utils";
import type { HealthReason, HealthStatus, HealthTrend, RelationshipHealth } from "@/lib/api/types";

const STATUS_STYLES: Record<HealthStatus, { dot: string; chip: string }> = {
  flourishing: {
    dot: "bg-status-flourishing",
    chip: "bg-status-flourishing/10 text-status-flourishing",
  },
  steady: { dot: "bg-status-active", chip: "bg-status-active/10 text-status-active" },
  needs_care: { dot: "bg-status-warning", chip: "bg-status-warning/10 text-status-warning" },
  strained: { dot: "bg-status-error", chip: "bg-status-error/10 text-status-error" },
  too_early: { dot: "bg-muted-foreground", chip: "bg-muted text-muted-foreground" },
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

/** Why the pair has its status, one plain sentence per signal. */
export function HealthReasons({ reasons }: { reasons: HealthReason[] }) {
  if (reasons.length === 0) return null;
  return (
    <ul className="space-y-2">
      {reasons.map((reason) => (
        <li
          key={`${reason.signal}-${reason.message}`}
          className={cn("border-l-2 pl-3 text-sm", TONE_STYLES[reason.tone])}
        >
          {reason.message}
        </li>
      ))}
    </ul>
  );
}
