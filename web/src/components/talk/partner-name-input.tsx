"use client";

import * as React from "react";
import { Input } from "@/components/ui/input";
import { PersonPicture } from "@/components/partners/person-picture";
import type { PartnerSummary } from "@/lib/api/types";
import { cn } from "@/lib/utils";

const MOST_SHOWN = 6;

/** People whose name has a word starting with what was typed. */
export function peopleNamed(people: PartnerSummary[], typed: string): PartnerSummary[] {
  const words = typed.trim().toLowerCase();
  if (!words) return [];
  return people
    .filter((person) => ` ${person.name.trim().toLowerCase()}`.includes(` ${words}`))
    .slice(0, MOST_SHOWN);
}

interface PartnerNameInputProps {
  id: string;
  value: string;
  /** Who to offer. Empty when there is nothing to complete. */
  people: PartnerSummary[];
  onType: (name: string) => void;
  onPick: (person: PartnerSummary) => void;
  className?: string;
  invalid?: boolean;
  describedBy?: string;
}

/**
 * A name field that completes to your people as you type: arrow keys and
 * Enter, or a tap. A name that isn't among them is still fine.
 */
export function PartnerNameInput({
  id,
  value,
  people,
  onType,
  onPick,
  className,
  invalid,
  describedBy,
}: PartnerNameInputProps) {
  const listId = React.useId();
  const [open, setOpen] = React.useState(false);
  const [activeId, setActiveId] = React.useState<string | null>(null);
  const shown = open ? peopleNamed(people, value) : [];
  const active = shown.findIndex((person) => person.id === activeId);
  const optionId = (index: number) => `${listId}-${index}`;

  const close = () => {
    setOpen(false);
    setActiveId(null);
  };
  const pick = (person: PartnerSummary) => {
    onPick(person);
    close();
  };

  const onKeyDown = (event: React.KeyboardEvent<HTMLInputElement>) => {
    if (event.nativeEvent.isComposing || shown.length === 0) return;
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      const step = event.key === "ArrowDown" ? 1 : -1;
      const to = Math.min(Math.max(active + step, -1), shown.length - 1);
      setActiveId(shown[to]?.id ?? null);
      if (to >= 0) document.getElementById(optionId(to))?.scrollIntoView({ block: "nearest" });
    } else if (event.key === "Enter") {
      const person = shown[active];
      if (person) {
        event.preventDefault();
        pick(person);
      }
    } else if (event.key === "Escape") {
      close();
    }
  };

  return (
    <div className="relative">
      <Input
        id={id}
        type="text"
        placeholder="e.g. David Miller"
        value={value}
        onChange={(event) => {
          onType(event.target.value);
          setOpen(true);
          setActiveId(null);
        }}
        onKeyDown={onKeyDown}
        onBlur={close}
        autoComplete="off"
        role="combobox"
        aria-autocomplete="list"
        aria-expanded={shown.length > 0}
        aria-controls={shown.length > 0 ? listId : undefined}
        aria-activedescendant={active >= 0 ? optionId(active) : undefined}
        aria-invalid={invalid}
        aria-describedby={describedBy}
        className={className}
      />
      {shown.length > 0 && (
        <ul
          id={listId}
          role="listbox"
          aria-label="Your people"
          className="absolute inset-x-0 top-full z-20 mt-1 max-h-72 overflow-y-auto rounded-2xl border border-border bg-card p-1 shadow-elevated"
        >
          {shown.map((person, index) => (
            <li
              key={person.id}
              id={optionId(index)}
              role="option"
              aria-selected={index === active}
              // Keeps the focus, and a phone's keyboard, in the field.
              onMouseDown={(event) => event.preventDefault()}
              onClick={() => pick(person)}
              className={cn(
                "flex min-h-12 cursor-pointer items-center gap-3 rounded-xl px-3 py-2 hover:bg-muted",
                index === active && "bg-muted",
              )}
            >
              <PersonPicture partnerId={person.id} name={person.name} className="h-9 w-9 text-base" />
              <span className="min-w-0 flex-1">
                <span className="block truncate font-semibold">{person.name}</span>
                {person.relationship_context && (
                  <span className="block truncate text-xs text-muted-foreground">
                    {person.relationship_context}
                  </span>
                )}
              </span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
