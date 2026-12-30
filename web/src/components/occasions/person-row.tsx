"use client";

import * as React from "react";
import { Check, PenLine } from "lucide-react";
import { PartnerAvatar } from "@/components/partners";
import { OUTLINE_ACTION, SOFT_ACTION, TEXT_ACTION } from "@/components/write/styles";
import { firstNameOf } from "@/components/write/suggestions";
import type { OccasionMark, OccasionPerson, OccasionSummary } from "@/lib/api/types";
import { cn } from "@/lib/utils";
import { HolidayComposer } from "./composer";

function when(iso: string): string {
  const at = new Date(iso);
  const today = new Date().toDateString() === at.toDateString();
  return today
    ? at.toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" })
    : at.toLocaleDateString(undefined, { day: "numeric", month: "short" });
}

/** The one line under a name: what has been said, either way. */
function lineFor(person: OccasionPerson, wish: string): string | null {
  if (person.skipped) return "Left out";
  if (person.said) {
    return person.said_by === "message" && person.said_at
      ? `You wished them well, ${when(person.said_at)}`
      : "You wished them well";
  }
  if (person.wished_you_at) return `Wished you ${wish}, ${when(person.wished_you_at)}`;
  return person.tags.join(", ") || null;
}

/** Someone on the holiday's page: where they stand, and a message to them. */
export function PersonRow({
  occasion,
  person,
  writing,
  onWriting,
  onMark,
}: {
  occasion: OccasionSummary;
  person: OccasionPerson;
  writing: boolean;
  onWriting: (writing: boolean) => void;
  onMark: (mark: OccasionMark) => void;
}) {
  const first = firstNameOf(person.name);
  const line = lineFor(person, occasion.wish);
  const composer = React.useId();
  const done = person.said || person.skipped;
  const open = writing && !done;
  // The button pressed gives way to another: keep the keyboard on this row.
  const row = React.useRef<HTMLLIElement>(null);
  const acted = React.useRef(false);
  React.useEffect(() => {
    if (!acted.current) return;
    acted.current = false;
    row.current?.querySelector("button")?.focus({ preventScroll: true });
  }, [done]);
  const change = (as: OccasionMark) => {
    acted.current = true;
    onMark(as);
  };
  return (
    <li
      ref={row}
      data-testid={`holiday-${person.name}`}
      data-said={person.said}
      className={cn("rounded-[24px] bg-card p-4 shadow-card", done && "bg-card/60 shadow-none")}
    >
      <div className="flex flex-wrap items-center gap-x-4 gap-y-3">
        <PartnerAvatar
          partnerId={person.partner_id}
          name={person.name}
          hasPhoto={person.has_photo}
          className="h-12 w-12 shrink-0 text-lg"
        />
        <div className="min-w-0 flex-1 basis-40">
          <h3 className="truncate font-serif text-lg font-semibold">{person.name}</h3>
          {line && (
            <p className="flex items-center gap-1.5 text-sm text-muted-foreground">
              {person.said && <Check className="h-4 w-4 shrink-0 text-primary" aria-hidden="true" />}
              <span className="min-w-0">{line}</span>
            </p>
          )}
        </div>
        {done ? (
          <button
            type="button"
            onClick={() => change("not_said")}
            aria-label={person.said ? `Undo: you haven't wished ${first} well` : `Put ${first} back`}
            className={cn(TEXT_ACTION, "text-sm")}
          >
            {person.said ? "Undo" : "Put back"}
          </button>
        ) : (
          <div className="flex min-w-0 flex-wrap items-center gap-2">
            <button
              type="button"
              aria-expanded={open}
              aria-controls={open ? composer : undefined}
              onClick={() => onWriting(!open)}
              aria-label={`Write to ${first}`}
              className={SOFT_ACTION}
            >
              <PenLine className="h-4 w-4" aria-hidden="true" />
              Write
            </button>
            <button
              type="button"
              onClick={() => change("said")}
              aria-label={`Done: you wished ${first} well`}
              className={OUTLINE_ACTION}
            >
              <Check className="h-4 w-4" aria-hidden="true" />
              Done
            </button>
            <button
              type="button"
              onClick={() => change("skipped")}
              aria-label={`Leave out ${first}`}
              className={cn(TEXT_ACTION, "px-1 text-sm")}
            >
              Leave out
            </button>
          </div>
        )}
      </div>
      {open && (
        // Begun again when the day's greetings change, with nothing left of the old.
        <HolidayComposer
          key={occasion.greetings[0]}
          id={composer}
          occasion={occasion}
          person={person}
          onSaid={() => change("said")}
        />
      )}
    </li>
  );
}
