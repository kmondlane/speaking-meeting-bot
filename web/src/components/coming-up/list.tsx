"use client";

import * as React from "react";
import { useSearchParams } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CalendarDays, Check } from "lucide-react";
import { EmptyState } from "@/components/common";
import { InlineErrorFallback } from "@/components/error";
import { listComingUp, markInsightSeen, parseError } from "@/lib/api";
import type { ComingUp, ComingUpItem } from "@/lib/api/types";
import { areaPath, AreaRow } from "./areas";
import { ComingUpCard } from "./item";
import { AREAS, inPlace, keyOf, type AreaId, type Placed } from "./order";
import { useSteady } from "./use-steady";

const KEY = ["coming-up"];

const titleOf = (id: AreaId) => AREAS.find((area) => area.id === id)?.title ?? "";

/** The time, moving on each minute, so what is over goes on a page left open. */
function useMinute(): number {
  const [now, setNow] = React.useState(() => Date.now());
  React.useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 60_000);
    return () => window.clearInterval(timer);
  }, []);
  return now;
}

/**
 * Coming up, on Home: what needs your attention across everyone, each item
 * leading to Write or Call for that person (core/coming_up.py). It opens on
 * the feed, all of it with the most pressing first (core/feed.py); a tap in the
 * row above shows one area instead, in the same order. Only you see it.
 * `shownAbove` is a call that already has its own card above, so while it is
 * live it isn't said twice.
 */
export function ComingUpList({ shownAbove }: { shownAbove?: string }) {
  const queryClient = useQueryClient();
  const { data, isLoading, error, refetch, dataUpdatedAt } = useQuery({
    queryKey: KEY,
    queryFn: listComingUp,
    // You come back here after answering someone: look again each time.
    refetchOnMount: "always",
    refetchInterval: 60_000,
  });
  const seen = useMutation({
    mutationFn: (item: ComingUpItem) => markInsightSeen(item.partner_id, item.id),
    onMutate: (item) =>
      queryClient.setQueryData<ComingUp>(KEY, (old) =>
        old && { items: old.items.filter((other) => other !== item) },
      ),
    onSettled: () => queryClient.invalidateQueries({ queryKey: KEY }),
  });

  const asked = useSearchParams().get("area");
  const area = AREAS.find(({ id }) => id === asked)?.id ?? null;

  const minute = useMinute();
  const { ranked, now } = React.useMemo(() => {
    const at = new Date(Math.max(minute, dataUpdatedAt));
    const items = (data?.items ?? []).filter(
      (item) => !(item.stage === "live" && item.open_path === `/talks/${shownAbove}`),
    );
    return { now: at, ranked: inPlace(items, at) };
  }, [data, dataUpdatedAt, minute, shownAbove]);
  const { shown, fresh, settle } = useSteady(ranked, dataUpdatedAt, refetch);

  const belongs = (placed: Placed) => !area || placed.area === area;
  // Who needs a look comes before all else, whichever part of Home you are in.
  const here = (placed: Placed) => belongs(placed) || placed.item.type === "safety";
  const kept = shown.filter(here);
  const came = fresh.filter(here);
  // With nothing left to read, there is nothing to keep still for.
  const inView = kept.length > 0 ? kept : came;
  const counts: Partial<Record<AreaId, number>> = {};
  for (const placed of ranked) counts[placed.area] = (counts[placed.area] ?? 0) + 1;
  // What came since you opened this one is counted once it shows.
  if (area) counts[area] = inView.filter(belongs).length;

  const root = React.useRef<HTMLDivElement>(null);
  const heading = React.useRef<HTMLHeadingElement>(null);
  /** From far down one view, to the start of the next. */
  const toStart = React.useCallback(() => {
    if ((root.current?.getBoundingClientRect().top ?? 0) < 0) root.current?.scrollIntoView();
    heading.current?.focus({ preventScroll: true });
  }, []);
  // After a tap, the start of the new view; with Back, where you left this one.
  // Before it is painted, so it never shows from somewhere else first.
  const picked = React.useRef(false);
  const last = React.useRef(area);
  React.useLayoutEffect(() => {
    if (last.current === area) return;
    last.current = area;
    if (picked.current) {
      picked.current = false;
      toStart();
      return;
    }
    // Safari doesn't always find the place again by itself. Used once: later
    // the browser knows better where you were.
    const { homeScroll, ...state } = window.history.state ?? {};
    if (typeof homeScroll !== "number") return;
    window.history.replaceState(state, "");
    const back = () => window.scrollTo(0, homeScroll);
    back();
    // And once more after its own try.
    const frame = window.requestAnimationFrame(back);
    return () => window.cancelAnimationFrame(frame);
  }, [area, toStart]);

  const pick = (next: AreaId | null) => {
    settle();
    if (next === area) return toStart();
    picked.current = true;
    window.history.replaceState({ ...window.history.state, homeScroll: window.scrollY }, "");
    // Next follows the address. Pushed here, before anything moves, so Back
    // finds this view as you left it; and with nothing to fetch it's instant.
    window.history.pushState(null, "", areaPath(next));
  };

  if (isLoading) {
    return (
      <div className="page-wide mx-auto w-full px-6 pt-2 md:px-10" aria-busy="true">
        <div className="h-11 w-full max-w-md animate-pulse rounded-full bg-muted motion-reduce:animate-none" />
        <div className="mt-4 space-y-4 lg:max-w-4xl">
          {[0, 1, 2].map((i) => (
            <div key={i} className="h-28 animate-pulse rounded-[24px] bg-muted motion-reduce:animate-none" />
          ))}
        </div>
      </div>
    );
  }

  const markSeen = ({ item }: Placed, card?: Element | null) => {
    if (card) {
      // On to the next card, so a keyboard or screen reader isn't left nowhere.
      const next = card.nextElementSibling ?? card.previousElementSibling;
      (next?.querySelector("a") ?? heading.current)?.focus({ preventScroll: true });
    }
    seen.mutate(item);
  };

  const nothing = ranked.length === 0;
  const since = kept.length > 0 ? came.length : 0;
  const look = inView.filter(({ item }) => item.type === "safety").length;
  return (
    <div ref={root}>
      {/* Said aloud too, since nothing else on the page moves. */}
      <p role="status" className="sr-only">
        {look > 0 && `${look} ${look === 1 ? "person needs" : "people need"} a look. `}
        {since > 0 && `${since} new`}
      </p>
      {!nothing && (
        // Stays at the top while you scroll, so another area is always a tap away.
        <div className="sticky top-0 z-30 bg-background/95 backdrop-blur supports-[backdrop-filter]:bg-background/85">
          <AreaRow current={area} counts={counts} fresh={since} onPick={pick} />
        </div>
      )}
      <div className="page-wide mx-auto w-full px-6 pt-2 md:px-10">
        {error && !data && (
          <InlineErrorFallback message={parseError(error).message} onRetry={() => refetch()} />
        )}
        {!nothing && (
          <section aria-label={area ? titleOf(area) : "Feed"}>
            {/* The row says it already; this is where a tap in it leads the reader. */}
            <h2 ref={heading} tabIndex={-1} className="sr-only">
              {area ? titleOf(area) : "Feed"}
            </h2>
            {/* Clear of the row when Tab brings a card back into view. */}
            <ul className="space-y-4 lg:max-w-4xl [&_a]:scroll-mt-20 [&_button]:scroll-mt-20">
              {inView.map((placed) => (
                <li key={keyOf(placed)}>
                  <ComingUpCard
                    placed={placed}
                    now={now}
                    area={area ? undefined : titleOf(placed.area)}
                    onSeen={
                      placed.item.type === "insight" ? (card) => markSeen(placed, card) : undefined
                    }
                  />
                </li>
              ))}
            </ul>
            {inView.length === 0 && (
              <EmptyState
                icon={<Check className="h-8 w-8" aria-hidden="true" />}
                title="Nothing here right now"
                action={{ label: "Back to the feed", onClick: () => pick(null) }}
              />
            )}
          </section>
        )}
        {data && nothing && (
          <EmptyState
            icon={<CalendarDays className="h-8 w-8" aria-hidden="true" />}
            title="Nothing needs you right now"
            action={{ label: "Write to someone", href: "/write" }}
          />
        )}
      </div>
    </div>
  );
}
