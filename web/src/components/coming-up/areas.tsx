"use client";

import * as React from "react";
import Link from "next/link";
import { cn } from "@/lib/utils";
import { AREAS, type AreaId } from "./order";

/** Where an area lives. The feed is Home itself. */
export function areaPath(area: AreaId | null): string {
  return area ? `/hub?area=${area}` : "/hub";
}

/** The start of the area before stays in view, so you can see there is one. */
const PEEK_PX = 40;

/**
 * The feed and each area of Home that has something in it, with how much. One
 * line at any width: on a phone it slides sideways, to where you are.
 */
export function AreaRow({
  current,
  counts,
  fresh,
  onPick,
}: {
  current: AreaId | null;
  counts: Partial<Record<AreaId, number>>;
  /** How much came to the one you are in since you opened it. A tap shows it. */
  fresh: number;
  onPick: (area: AreaId | null) => void;
}) {
  const row = React.useRef<HTMLElement>(null);
  React.useEffect(() => {
    const here = row.current?.querySelector<HTMLElement>("[aria-current]");
    // Only the row slides: scrollIntoView would move the page as well.
    if (here) row.current?.scrollTo({ left: here.offsetLeft - PEEK_PX });
  }, [current]);

  const views: { id: AreaId | null; title: string; count?: number }[] = [
    { id: null, title: "Feed" },
    // The one you are in stays when you've done the last thing in it.
    ...AREAS.filter(({ id }) => counts[id] || id === current).map((area) => ({
      ...area,
      count: counts[area.id],
    })),
  ];
  return (
    <nav
      ref={row}
      aria-label="Feed and areas"
      className="page-wide relative mx-auto w-full overflow-x-auto px-6 py-2 [scrollbar-width:none] md:px-10 [&::-webkit-scrollbar]:hidden"
    >
      <ul className="flex w-max gap-2">
        {views.map(({ id, title, count }) => {
          const here = id === current;
          return (
            <li key={title}>
              <Link
                href={areaPath(id)}
                prefetch={false}
                aria-current={here ? "page" : undefined}
                onClick={(event) => {
                  // A new tab or window opens at the address, as any link does.
                  if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
                  event.preventDefault();
                  onPick(id);
                }}
                className={cn(
                  "flex min-h-11 items-center gap-2 whitespace-nowrap rounded-full px-4 text-sm font-semibold transition-colors motion-reduce:transition-none",
                  "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring",
                  here
                    ? "bg-primary text-primary-foreground focus-visible:ring-foreground"
                    : "bg-card text-foreground shadow-sm hover:bg-muted",
                )}
              >
                {title}{" "}
                {Boolean(count) && (
                  <span className={cn("tabular-nums", !here && "text-muted-foreground")}>{count}</span>
                )}{" "}
                {here && fresh > 0 && (
                  <span className="-mr-1.5 rounded-full bg-card px-2 py-0.5 text-xs font-bold text-secondary">
                    {fresh} new
                  </span>
                )}
              </Link>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}
