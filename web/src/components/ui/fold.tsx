"use client";

import * as React from "react";
import { ChevronDown } from "lucide-react";
import { cn } from "@/lib/utils";

/** How long the page may take to load its cards when opened at a fold's address. */
const FOLLOW_MS = 10_000;

/**
 * A section folded to its heading and one short line, on the browser's own
 * details/summary, so it works by keyboard. It opens by itself when the
 * address ends in #id, or when `attention` says something in it shouldn't
 * wait unseen. What's inside stays in the page while folded.
 */
export function Fold({
  id,
  headingId,
  title,
  summary,
  level: Heading = "h2",
  attention = false,
  className,
  bodyClassName,
  children,
}: {
  id?: string;
  headingId: string;
  title: string;
  summary?: React.ReactNode;
  level?: "h2" | "h3";
  attention?: boolean;
  className?: string;
  bodyClassName?: string;
  children?: React.ReactNode;
}) {
  const [open, setOpen] = React.useState(attention);
  const section = React.useRef<HTMLElement>(null);

  React.useEffect(() => {
    if (attention) setOpen(true);
  }, [attention]);

  // The cards above load after the browser has looked for #id and push it
  // down, so stay with it while the page grows, until the person moves or the
  // page has had time to load.
  React.useEffect(() => {
    if (!id) return;
    let stop = () => {};
    const follow = () => {
      if (window.location.hash !== `#${id}`) return;
      stop();
      setOpen(true);
      const go = () => section.current?.scrollIntoView();
      const watch = new ResizeObserver(go);
      const moves = ["wheel", "touchstart", "pointerdown", "keydown"] as const;
      const end = () => {
        watch.disconnect();
        window.clearTimeout(timer);
        moves.forEach((m) => window.removeEventListener(m, end));
      };
      const timer = window.setTimeout(end, FOLLOW_MS);
      moves.forEach((m) => window.addEventListener(m, end, { passive: true }));
      watch.observe(document.body);
      go();
      stop = end;
    };
    follow();
    window.addEventListener("hashchange", follow);
    return () => {
      stop();
      window.removeEventListener("hashchange", follow);
    };
  }, [id]);

  return (
    <section ref={section} id={id} aria-labelledby={headingId} className={cn("min-w-0 scroll-mt-24", className)}>
      <details open={open} onToggle={(e) => setOpen(e.currentTarget.open)} className="group/fold">
        <summary className="flex min-h-14 cursor-pointer list-none items-center gap-3 rounded-2xl bg-card px-4 py-3 shadow-sm hover:bg-muted/50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring [&::-webkit-details-marker]:hidden">
          <span className="min-w-0 flex-1">
            <Heading id={headingId} className="font-serif text-lg font-semibold leading-snug">
              {title}
            </Heading>
            {summary && (
              <span className="block text-sm text-muted-foreground [overflow-wrap:anywhere]">{summary}</span>
            )}
          </span>
          <ChevronDown
            className="h-5 w-5 shrink-0 text-muted-foreground transition-transform group-open/fold:rotate-180 motion-reduce:transition-none"
            aria-hidden="true"
          />
        </summary>
        <div className={cn("mt-3", bodyClassName)}>{children}</div>
      </details>
    </section>
  );
}
