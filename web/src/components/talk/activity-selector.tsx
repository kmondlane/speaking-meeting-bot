"use client";

import { Info, Megaphone, Moon, SlidersHorizontal, type LucideIcon } from "lucide-react";
import { cn } from "@/lib/utils";
import type { CallKind, FacilitatorActivity } from "@/types/talk";

/**
 * How active the facilitator is in a call.
 *
 * Follows the Stitch "Facilitation Intensity" card (session_setup_identity_15):
 * a titled card, the choice, and a note saying what the choice means. The
 * design's three-stop slider is two choices here, as radio cards like the
 * persona list beside it.
 */
interface ActivityOption {
  id: FacilitatorActivity;
  name: string;
  icon: LucideIcon;
  description: string;
  note: string;
  /** The same, as the invited person reads it on the invite. */
  invitee: string;
  /** Where the kind of call changes what it does (core/referee.py opening_lines). */
  byKind?: Partial<Record<CallKind, { note: string; invitee: string }>>;
}

export const ACTIVITY_OPTIONS: ActivityOption[] = [
  {
    id: "lead",
    name: "Lead from the start",
    icon: Megaphone,
    description: "Opens the call and keeps it fair.",
    note: "It sets the ground rules, asks each of you in turn what you want from the call, keeps turns fair, helps after a long pause and steps in when needed.",
    invitee:
      "It opens with the ground rules, asks each of you what you want from the call, and steps in when needed.",
    byKind: {
      catch_up: {
        note: "It asks each of you in turn what's been on your mind, keeps turns fair, helps after a long pause and steps in when needed.",
        invitee: "It asks each of you what's been on your mind, and steps in when needed.",
      },
      decide: {
        note: "It asks you to take turns, asks each of you what you're deciding and what matters to you, keeps turns fair, helps after a long pause and steps in when needed.",
        invitee:
          "It asks you to take turns, asks each of you what you're deciding and what matters to you, and steps in when needed.",
      },
    },
  },
  {
    id: "background",
    name: "Stay in the background",
    icon: Moon,
    description: "Quiet unless it's needed.",
    note: "It greets you, then speaks only when things get hostile, tense or one-sided, or now and then after a long pause.",
    invitee:
      "It says hello, then stays mostly quiet. It speaks when you ask it, if things get heated or one-sided, or now and then after a long pause.",
  },
];

export const DEFAULT_ACTIVITY: FacilitatorActivity = "lead";

function wording(option: ActivityOption, kind?: CallKind) {
  return (kind && option.byKind?.[kind]) || option;
}

export function inviteeActivity(activity?: FacilitatorActivity, kind?: CallKind): string {
  const option = ACTIVITY_OPTIONS.find((o) => o.id === activity) ?? ACTIVITY_OPTIONS[0]!;
  return wording(option, kind).invitee;
}

export function activityName(activity?: FacilitatorActivity): string {
  return (ACTIVITY_OPTIONS.find((o) => o.id === activity) ?? ACTIVITY_OPTIONS[0]!).name;
}

export interface ActivitySelectorProps {
  value?: FacilitatorActivity;
  /** The kind of call, which changes what leading does. */
  kind?: CallKind;
  onChange: (value: FacilitatorActivity) => void;
  disabled?: boolean;
}

export function ActivitySelector({
  value,
  kind,
  onChange,
  disabled = false,
}: ActivitySelectorProps) {
  const current = ACTIVITY_OPTIONS.find((o) => o.id === value) ?? ACTIVITY_OPTIONS[0]!;

  return (
    <section
      aria-labelledby="facilitation-activity-title"
      className="rounded-card border border-border/70 bg-card p-5 shadow-card"
    >
      <div className="mb-4 flex items-center gap-2">
        <SlidersHorizontal className="h-4 w-4 text-secondary" aria-hidden="true" />
        <h2 id="facilitation-activity-title" className="font-serif text-lg font-medium text-foreground">
          How active should it be?
        </h2>
      </div>

      <div
        className="grid grid-cols-1 gap-3 sm:grid-cols-2"
        role="radiogroup"
        aria-labelledby="facilitation-activity-title"
      >
        {ACTIVITY_OPTIONS.map((option) => {
          const isSelected = option.id === current.id;
          const Icon = option.icon;
          return (
            <button
              key={option.id}
              type="button"
              role="radio"
              aria-checked={isSelected}
              disabled={disabled}
              onClick={() => onChange(option.id)}
              className={cn(
                "flex items-start gap-3 rounded-card border p-4 text-left transition-all",
                "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2",
                isSelected
                  ? "border-primary bg-primary/5 shadow-sm"
                  : "border-input bg-background hover:border-muted-foreground/50 hover:bg-accent/50",
                disabled && "cursor-not-allowed opacity-50"
              )}
            >
              <span
                className={cn(
                  "flex h-10 w-10 shrink-0 items-center justify-center rounded-lg",
                  isSelected ? "bg-primary text-primary-foreground" : "bg-muted text-muted-foreground"
                )}
              >
                <Icon className="h-5 w-5" aria-hidden="true" />
              </span>
              <span className="min-w-0">
                <span className="block font-medium text-foreground">{option.name}</span>
                <span className="block text-sm text-muted-foreground">{option.description}</span>
              </span>
            </button>
          );
        })}
      </div>

      <p
        className="mt-4 flex items-start gap-2 rounded-xl bg-muted px-4 py-3 text-sm text-foreground"
        aria-live="polite"
      >
        <Info className="mt-0.5 h-4 w-4 shrink-0 text-secondary" aria-hidden="true" />
        <span>
          {wording(current, kind).note} Either way, name-calling, insults or threats get a short, calm call-out
          once that person has finished speaking.
        </span>
      </p>
    </section>
  );
}
