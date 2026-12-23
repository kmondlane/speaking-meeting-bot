"use client";

import * as React from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { PenLine, Phone, Plus } from "lucide-react";
import { cn } from "@/lib/utils";

/**
 * The two things to start, where "New Talk" used to be (Kris, 2026-12-18):
 * a message (found with Diadi's help, sent by you), which comes first because
 * most things only need one, or a call (Diadi joins you both and facilitates).
 */
export const START_ACTIONS = [
  { href: "/write", icon: PenLine, label: "Write", hint: "Write to someone" },
  { href: "/talks/new", icon: Phone, label: "Call", hint: "Plan a call with someone" },
] as const;

interface StartMenuProps {
  /** Where the two choices open: beside the thin rail, above the phone's bar,
   * or under the button in Home's header. */
  side: "right" | "top" | "below";
  /** The button's name, where the page already has another of these. */
  label?: string;
  className?: string;
}

/**
 * One button for both, where there isn't room for two: the phone's bottom bar,
 * the thin rail and Home's header. It opens the two choices; Escape, a click elsewhere or
 * tabbing past them closes it.
 */
export function StartMenu({ side, label = "New message or call", className }: StartMenuProps) {
  const pathname = usePathname();
  const id = React.useId();
  const root = React.useRef<HTMLDivElement>(null);
  const button = React.useRef<HTMLButtonElement>(null);
  const [open, setOpen] = React.useState(false);
  // The rail scrolls inside itself, which would clip the choices, so beside it
  // they're placed against the window instead.
  const [at, setAt] = React.useState<React.CSSProperties>();

  React.useEffect(() => setOpen(false), [pathname]);

  React.useEffect(() => {
    if (!open) return;
    const close = () => setOpen(false);
    const onPointer = (event: PointerEvent) => {
      if (!root.current?.contains(event.target as Node)) close();
    };
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      close();
      button.current?.focus();
    };
    document.addEventListener("pointerdown", onPointer);
    document.addEventListener("keydown", onKey);
    window.addEventListener("resize", close);
    return () => {
      document.removeEventListener("pointerdown", onPointer);
      document.removeEventListener("keydown", onKey);
      window.removeEventListener("resize", close);
    };
  }, [open]);

  const toggle = () => {
    if (side === "right" && button.current) {
      const box = button.current.getBoundingClientRect();
      setAt({ top: box.top, left: box.right + 16 });
    }
    setOpen((was) => !was);
  };

  return (
    <div
      ref={root}
      className={cn("relative", className)}
      onBlur={(event) => {
        // null: focus left for nothing in particular (a tap on the page, a
        // switch of window), which the pointer handler looks after.
        if (event.relatedTarget && !event.currentTarget.contains(event.relatedTarget)) setOpen(false);
      }}
    >
      <button
        ref={button}
        type="button"
        onClick={toggle}
        aria-expanded={open}
        aria-controls={open ? id : undefined}
        aria-label={label}
        data-tip={open || side === "below" ? undefined : label}
        className={cn(
          "group flex flex-col items-center gap-0.5 rounded-2xl text-xs font-semibold text-foreground",
          "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:ring-offset-card",
          side !== "top" && "rounded-full",
        )}
      >
        <span
          className={cn(
            "flex items-center justify-center rounded-full bg-secondary text-secondary-foreground transition-colors group-hover:bg-secondary/90",
            side === "right" && "h-11 w-11",
            side === "top" && "h-12 w-12 shadow-elevated",
            side === "below" && "h-12 w-12 shadow-sm",
          )}
        >
          <Plus
            className={cn("h-5 w-5 transition-transform motion-reduce:transition-none", open && "rotate-45")}
            aria-hidden="true"
          />
        </span>
        {side === "top" && "New"}
      </button>

      {open && (
        <div
          id={id}
          role="group"
          aria-label="Start something"
          style={side === "right" ? at : undefined}
          className={cn(
            "z-50 w-64 rounded-3xl border border-border/60 bg-card p-2 text-card-foreground shadow-elevated",
            "animate-in fade-in-0 duration-150 motion-reduce:animate-none",
            side === "right" && "fixed slide-in-from-left-1",
            side === "top" && "absolute bottom-full left-1/2 mb-3 -translate-x-1/2",
            // Its button stands one in from the right edge, by the avatar.
            side === "below" && "absolute -right-14 top-full mt-3",
          )}
        >
          {START_ACTIONS.map(({ href, icon: Icon, label, hint }) => (
            <Link
              key={href}
              href={href}
              aria-label={label}
              onClick={() => setOpen(false)}
              className="flex min-h-14 items-center gap-3 rounded-2xl px-3 py-2 transition-colors hover:bg-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
            >
              <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-muted text-foreground">
                <Icon className="h-[18px] w-[18px]" aria-hidden="true" />
              </span>
              <span className="min-w-0">
                <span className="block text-sm font-semibold">{label}</span>
                <span className="block text-xs text-muted-foreground">{hint}</span>
              </span>
            </Link>
          ))}
        </div>
      )}
    </div>
  );
}
