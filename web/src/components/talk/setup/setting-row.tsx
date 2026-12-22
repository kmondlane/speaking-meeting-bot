"use client";

import * as React from "react";
import { ChevronDown } from "lucide-react";
import { cn } from "@/lib/utils";

/**
 * One thing that is already set, after the folded cards of the Stitch
 * "Starting a Conversation" screen (session_setup_identity_1): what it is, what
 * it's set to, and the choice itself underneath when you open it.
 */
export function SettingRow({
  label,
  value,
  open,
  onToggle,
  aside,
  children,
}: {
  label: string;
  value: string;
  open: boolean;
  onToggle: () => void;
  /** A control beside the value while the row is closed. */
  aside?: React.ReactNode;
  children: React.ReactNode;
}) {
  const id = React.useId();
  return (
    <div>
      {/* The button covers the whole row; the aside sits on top of it. */}
      <div className="group relative flex items-center gap-3 px-6 py-3">
        <button
          type="button"
          onClick={onToggle}
          aria-expanded={open}
          aria-controls={open ? id : undefined}
          aria-label={`${label}: ${value}`}
          className="min-h-11 min-w-0 flex-1 text-left after:absolute after:inset-0 after:rounded-[1.5rem] focus-visible:outline-none focus-visible:after:ring-2 focus-visible:after:ring-inset focus-visible:after:ring-ring"
        >
          <span className="block text-sm text-muted-foreground">{label}</span>
          <span className={cn("block font-serif text-lg leading-snug", !open && "line-clamp-2")}>
            {value}
          </span>
        </button>
        {!open && aside && <div className="relative z-10">{aside}</div>}
        <ChevronDown
          className={cn(
            "h-5 w-5 shrink-0 text-muted-foreground transition-transform group-hover:text-foreground motion-reduce:transition-none",
            open && "rotate-180",
          )}
          aria-hidden="true"
        />
      </div>
      {open && (
        <div id={id} role="group" aria-label={label} className="px-6 pb-6 pt-1">
          {children}
        </div>
      )}
    </div>
  );
}
