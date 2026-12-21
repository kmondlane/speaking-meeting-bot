"use client";

import * as React from "react";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { ArrowRight, Lock } from "lucide-react";
import { InlineErrorFallback } from "@/components/error";
import { getActivity, parseError } from "@/lib/api";
import { cn } from "@/lib/utils";
import { countsOf, monthsOf, recentDays, weeksOf, type Day } from "./days";

/** One green, light to dark, around the wreath's leaf (partners/wreath.ts). */
const GREENS = ["", "#8DAF8B", "#66906F", "#457255", "#23482F"] as const;
/** A busier day's leaf is bigger too, so the shade isn't all there is to go by. */
const SIZES = [0, 0.66, 0.8, 0.92, 1] as const;
const LEAF = "M2 18C1 8 7 2 18 2C19 12 13 19 2 18Z";
const RIB = "M2.4 17.6Q9 12.5 15 5.2Q10.5 12.8 2.4 17.6Z";
/** The gold in the middle of the wreath's flowers: a day with a call. */
const GOLD = "#E0A93B";

/** One day, as cut paper: a leaf, a berry for a call, or a small bare round. */
const Mark = React.memo(function Mark({ level, call }: { level: Day["level"]; call: boolean }) {
  const size = SIZES[level];
  return (
    <svg viewBox="0 0 20 20" aria-hidden="true" className="block h-full w-full overflow-visible">
      {level === 0 ? (
        <circle cx="10" cy="10" r="3.2" fill="#F8F6F2" stroke="#BFCDB8" strokeWidth="0.8" />
      ) : (
        <g transform={`translate(${10 - 10 * size} ${10 - 10 * size}) scale(${size})`}>
          <path d={LEAF} transform="translate(0.5 1.1)" fill="#1C2A22" opacity="0.16" />
          <path d={LEAF} fill={GREENS[level]} />
          <path d={RIB} fill="#E1E9DA" />
        </g>
      )}
      {call && (
        <circle cx="15" cy="14.6" r="3.7" fill={GOLD} stroke="#E1E9DA" strokeWidth="1.2" />
      )}
    </svg>
  );
});

const MOVES: Record<string, number> = {
  ArrowUp: -1,
  ArrowDown: 1,
  ArrowLeft: -7,
  ArrowRight: 7,
};

function longDate(date: Date): string {
  return date.toLocaleDateString(undefined, {
    weekday: "long",
    month: "long",
    day: "numeric",
    year: "numeric",
  });
}

/** Every day is a button, but only one is a tab stop; arrows move from it. */
const Days = React.memo(function Days({
  days,
  onShow,
  onHide,
}: {
  days: Day[];
  onShow: (index: number, cell: HTMLElement) => void;
  onHide: () => void;
}) {
  const [stop, setStop] = React.useState<number | null>(null);
  const current = Math.min(stop ?? days.length - 1, days.length - 1);
  const cellOf = (target: EventTarget) =>
    (target as Element).closest<HTMLButtonElement>("button[data-day]");
  const show = (target: EventTarget) => {
    const cell = cellOf(target);
    if (cell) onShow(Number(cell.dataset.day), cell);
  };
  return (
    <div
      role="group"
      aria-label="Days. Arrow keys move between them."
      className="grid grid-flow-col grid-rows-7"
      style={{ gridTemplateColumns: `repeat(${weeksOf(days)}, minmax(0, 1fr))` }}
      onPointerOver={(event) => {
        if (event.pointerType === "mouse") show(event.target);
      }}
      onPointerLeave={(event) => {
        if (event.pointerType === "mouse") onHide();
      }}
      onClick={(event) => {
        const cell = cellOf(event.target);
        if (!cell) return;
        setStop(Number(cell.dataset.day));
        show(cell);
      }}
      onFocus={(event) => {
        if (event.target.matches(":focus-visible")) show(event.target);
      }}
      onBlur={onHide}
      onKeyDown={(event) => {
        if (event.key === "Escape") return onHide();
        const by = MOVES[event.key];
        if (by === undefined) return;
        event.preventDefault();
        const next = current + by;
        if (next < 0 || next >= days.length) return;
        setStop(next);
        event.currentTarget.querySelector<HTMLElement>(`[data-day="${next}"]`)?.focus();
      }}
    >
      {days.map((day, index) => (
        <button
          key={index}
          type="button"
          data-day={index}
          data-level={day.level}
          tabIndex={index === current ? 0 : -1}
          aria-label={`${longDate(day.date)}: ${countsOf(day)}`}
          // The first day sits on its own weekday; the rest follow it.
          style={index === 0 ? { gridRowStart: day.date.getDay() + 1 } : undefined}
          className="aspect-square min-w-0 rounded-[5px] p-[8%] hover:bg-white/70 focus-visible:bg-white/70 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          <Mark level={day.level} call={day.calls > 0} />
        </button>
      ))}
    </div>
  );
});

/**
 * Home's graph: the past 90 days a day at a time, laid out like GitHub's
 * contribution graph and cut from the same paper as the wreaths on People. A
 * day's leaf is darker and bigger the more messages and calls it had, across
 * everyone; a gold berry marks a day with a call. Only what Diadi kept is
 * counted (core/activity.py), so with no history there is no graph.
 */
export function ActivityGraph() {
  const { data, error, isLoading, refetch, dataUpdatedAt } = useQuery({
    queryKey: ["activity"],
    queryFn: getActivity,
  });
  // As of the latest answer, so the day turns over on a page left open.
  const days = React.useMemo(
    () => recentDays(data?.days ?? [], dataUpdatedAt ? new Date(dataUpdatedAt) : new Date()),
    [data, dataUpdatedAt],
  );
  const months = React.useMemo(() => monthsOf(days), [days]);
  const weeks = weeksOf(days);
  const active = days.filter((day) => day.level > 0);
  const total = active.reduce(
    (sum, day) => ({ messages: sum.messages + day.messages, calls: sum.calls + day.calls }),
    { messages: 0, calls: 0 },
  );

  const [tip, setTip] = React.useState<{ index: number; top: number; left: number } | null>(null);
  const show = React.useCallback((index: number, cell: HTMLElement) => {
    const box = cell.getBoundingClientRect();
    // Kept clear of the window's edges: the tip is at most 15rem wide.
    const left = Math.min(Math.max(box.left + box.width / 2, 128), window.innerWidth - 128);
    setTip({ index, top: box.top - 6, left });
  }, []);
  const hide = React.useCallback(() => setTip(null), []);
  // The tip is placed against the window, so it goes when anything scrolls.
  const shown = tip !== null;
  React.useEffect(() => {
    if (!shown) return;
    window.addEventListener("scroll", hide, true);
    return () => window.removeEventListener("scroll", hide, true);
  }, [shown, hide]);

  // On a narrow phone the weeks may not all fit: start at today and scroll back.
  const scroller = React.useRef<HTMLDivElement>(null);
  const drawn = active.length > 0;
  React.useLayoutEffect(() => {
    if (drawn && scroller.current) scroller.current.scrollLeft = scroller.current.scrollWidth;
  }, [drawn]);

  if (isLoading) {
    return <div className="h-80 animate-pulse rounded-[24px] bg-muted" aria-busy="true" />;
  }
  if (error && !data) {
    return <InlineErrorFallback message={parseError(error).message} onRetry={() => refetch()} />;
  }

  const day = tip ? days[tip.index] : undefined;
  return (
    <section
      aria-labelledby="activity-title"
      data-testid="activity-graph"
      className={cn(
        "rounded-[24px] border border-[#CBD7C3] bg-[#E1E9DA] px-5 py-5 shadow-card lg:px-7 lg:py-6",
        // Three months are narrow: with the room, the words go beside them.
        drawn &&
          "lg:grid lg:grid-cols-[minmax(0,1fr)_minmax(0,32rem)] lg:grid-rows-[auto_auto_1fr] lg:gap-x-10",
      )}
    >
      <h2
        id="activity-title"
        className="text-balance font-serif text-[22px] font-semibold leading-snug lg:text-2xl"
      >
        {drawn
          ? `In touch on ${active.length} ${active.length === 1 ? "day" : "days"} in the past 90 days`
          : "No messages or calls in the past 90 days"}
      </h2>
      {drawn ? (
        <>
          <p className="mt-1 text-sm text-[#4A5148]" data-testid="activity-total">
            {countsOf(total)}, across everyone.
          </p>
          <div className="mt-4 flex max-w-[32rem] gap-2 lg:col-start-2 lg:row-span-3 lg:row-start-1 lg:mt-0">
            <div
              aria-hidden="true"
              className="hidden shrink-0 grid-rows-7 pt-5 text-[11px] leading-none text-[#4A5148] sm:grid"
            >
              {["", "Mon", "", "Wed", "", "Fri", ""].map((name, i) => (
                <span key={i} className="flex items-center">
                  {name}
                </span>
              ))}
            </div>
            <div
              ref={scroller}
              className="-mx-[18px] -my-1 min-w-0 flex-1 overflow-x-auto py-1 sm:mx-0 [scrollbar-width:none]"
            >
              <div className="min-w-[336px]">
                <div
                  aria-hidden="true"
                  className="relative h-5 text-[11px] leading-none text-[#4A5148]"
                >
                  {months.map(({ week, name }) => (
                    <span
                      key={week}
                      className="absolute top-0.5"
                      style={{ left: `${(week / weeks) * 100}%` }}
                    >
                      {name}
                    </span>
                  ))}
                </div>
                <Days days={days} onShow={show} onHide={hide} />
              </div>
            </div>
          </div>
          <div className="mt-3 flex flex-wrap items-center justify-between gap-x-6 gap-y-2 text-xs text-[#4A5148] lg:mt-6 lg:content-end lg:gap-y-3">
            <p className="flex items-start gap-1.5">
              <Lock className="mt-px h-3.5 w-3.5 shrink-0" aria-hidden="true" />
              From the chats you brought in, WhatsApp calls to you and your calls with Diadi. Only
              you see this.
            </p>
            <div className="flex items-center gap-4" aria-hidden="true">
              <span className="flex items-center gap-1">
                <span className="mr-0.5">Fewer</span>
                {([0, 1, 2, 3, 4] as const).map((level) => (
                  <span key={level} className="h-4 w-4">
                    <Mark level={level} call={false} />
                  </span>
                ))}
                <span className="ml-0.5">More</span>
              </span>
              <span className="flex items-center gap-1.5">
                <span className="h-2.5 w-2.5 rounded-full" style={{ background: GOLD }} />
                A call
              </span>
            </div>
          </div>
        </>
      ) : (
        <>
          <p className="mt-1.5 max-w-[60ch] text-sm text-[#4A5148]">
            Each day you’re in touch with someone shows here as a leaf, from the chats you bring in
            and the calls you have.
          </p>
          <Link
            href="/account#whatsapp"
            className="mt-2 inline-flex min-h-11 items-center gap-1.5 rounded text-sm font-semibold text-[#2C5640] hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          >
            Bring in a chat
            <ArrowRight className="h-4 w-4" aria-hidden="true" />
          </Link>
        </>
      )}

      {tip && day && (
        <div
          // Each day's button says the same to a screen reader.
          aria-hidden="true"
          data-testid="activity-day"
          style={{ top: tip.top, left: tip.left }}
          className="pointer-events-none fixed z-50 w-max max-w-[15rem] -translate-x-1/2 -translate-y-full rounded-2xl bg-foreground px-3 py-2 text-center text-xs text-background shadow-elevated"
        >
          <span className="block text-sm font-semibold">{countsOf(day)}</span>
          <span className="block opacity-80">{longDate(day.date)}</span>
        </div>
      )}
    </section>
  );
}
