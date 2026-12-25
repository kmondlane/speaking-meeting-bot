"use client";

import * as React from "react";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { ArrowRight, ChevronDown } from "lucide-react";
import { InlineErrorFallback } from "@/components/error";
import { getActivity, getWhatsAppLink, parseError } from "@/lib/api";
import { cn } from "@/lib/utils";
import { flower, INK } from "@/components/partners/wreath";
import type { DayTone } from "@/lib/api/types";
import { BOX, useBreeze, type Hold, type Pad } from "./breeze";
import { countsOf, filesOf, monthsOf, recentDays, toneOf, TONES, weeksOf, type Day } from "./days";

/** A busier day's leaf is bigger. */
const SIZES = [0, 0.52, 0.68, 0.84, 1] as const;
/** The gold in the middle of the wreath's flowers: a day with a call. */
const GOLD = "#E0A93B";
const PAPER = "#E1E9DA";

/**
 * A shape for each status, in the wreath's own paper (partners/wreath.ts). As
 * there, the shape says it as much as the colour: some people can't tell the
 * red from the green. Drawn in a 30 by 20 box, each from its stalk to its tip.
 */
type Point = readonly [x: number, y: number];
const LEAVES: Record<
  Exclude<DayTone, "flourishing">,
  { d: string; rib: string; stalk: Point; tip: Point }
> = {
  // One broad open leaf.
  steady: {
    d: "M3 17.5C2 7 12 1 28 2.5C27 14 16 21 3 17.5Z",
    rib: "M3.8 17Q14 12.5 23 5.6Q15 14 3.8 17Z",
    stalk: [3, 17.5],
    tip: [28, 2.5],
  },
  // A leaf that hangs.
  needs_care: {
    d: "M4 2C15 0 24 6 26 19C13 19.5 4 13 4 2Z",
    rib: "M4.6 2.8Q14 8 22 15.6Q12 10.6 4.6 2.8Z",
    stalk: [4, 2],
    tip: [26, 19],
  },
  // A thin one, curled in.
  strained: {
    d: "M3 17C5 6 17 0.5 25 5.5C29 8.5 26 13 22.5 11.5C24.5 9 21.5 7.5 18 8C12 9 7.5 12.5 3 17Z",
    rib: "M5.4 13.6Q11 6.8 19 5.4Q12 8.2 5.4 13.6Z",
    stalk: [3, 17],
    tip: [26, 6],
  },
};

/** Closed, when Diadi can't say. */
const BUD = { stalk: [5, 15], tip: [25, 5] } as const;

/** A flourishing day is the wreath's own flower. */
const FLOWER = flower(15, 10, 10.4, -90);

/**
 * How a day's leaf lies: a few degrees off the others, as leaves do, but never
 * enough to look like another status. It goes by the date, so it stays put.
 */
function lieOf({ date, tone }: Pick<Day, "date" | "tone">): number {
  const n = Math.imul(date.getFullYear() * 372 + date.getMonth() * 31 + date.getDate(), 2654435761);
  const share = ((n ^ (n >>> 15)) >>> 0) / 4294967296 - 0.5;
  return Math.round(share * (tone === "flourishing" ? 40 : 13));
}

/** Where a day's leaf is held, for the breeze to turn it on; null with no leaf. */
function holdOf(day: Day): Hold | null {
  if (day.level === 0) return null;
  if (day.tone === "flourishing") return { x: 0, y: 0, heading: null };
  const { stalk, tip } = day.tone ? LEAVES[day.tone] : BUD;
  const lie = (lieOf(day) * Math.PI) / 180;
  const size = SIZES[day.level];
  const [x, y] = [(stalk[0] - 15) * size, (stalk[1] - 10) * size];
  return {
    x: x * Math.cos(lie) - y * Math.sin(lie),
    y: x * Math.sin(lie) + y * Math.cos(lie),
    heading: Math.atan2(tip[1] - stalk[1], tip[0] - stalk[0]) + lie,
  };
}

/** A day as cut paper: its leaf or flower, a closed bud when Diadi can't say, a dot. */
const Mark = React.memo(function Mark({
  level,
  tone,
  call = false,
  lie = 0,
}: {
  level: Day["level"];
  tone: DayTone | null;
  call?: boolean;
  lie?: number;
}) {
  const size = SIZES[level];
  const leaf = tone && tone !== "flourishing" ? LEAVES[tone] : null;
  // The berry grows at the stalk, or at the edge of a flower's petals: its
  // middle is the same gold.
  const [berryX, berryY] = tone === "flourishing" ? [23.6, 17] : (leaf ?? BUD).stalk;
  return (
    <svg
      viewBox={`${15 - BOX.width / 2} ${10 - BOX.height / 2} ${BOX.width} ${BOX.height}`}
      aria-hidden="true"
      className="block h-full w-full overflow-visible"
    >
      {level === 0 ? (
        <circle cx="15" cy="10" r="1.6" fill="#A9BBA3" />
      ) : (
        <g transform={`translate(15 10) rotate(${lie}) scale(${size}) translate(-15 -10)`}>
          {tone === "flourishing" ? (
            FLOWER.map((shape, i) => <path key={i} {...shape} />)
          ) : leaf ? (
            <>
              <path d={leaf.d} transform="translate(0.5 1)" fill="#1C2A22" opacity="0.16" />
              <path d={leaf.d} fill={INK[tone!]} />
              <path d={leaf.rib} fill={PAPER} />
            </>
          ) : (
            <path
              d="M5 15C7 7 15 4 25 5C23 13 15 17 5 15Z"
              fill="#F8F6F2"
              stroke={INK.too_early}
              strokeWidth="1.4"
            />
          )}
          {call && (
            // As big on a small leaf as on a big one.
            <circle
              cx={berryX}
              cy={berryY}
              r={2.7 / size}
              fill={GOLD}
              stroke={PAPER}
              strokeWidth={1 / size}
            />
          )}
        </g>
      )}
    </svg>
  );
});

/** A cursor that stays this long on a day is reading it, not passing through. */
const SETTLE_MS = 140;

const MOVES: Record<string, number> = {
  ArrowUp: -1,
  ArrowDown: 1,
  ArrowLeft: -7,
  ArrowRight: 7,
};

/** What a day's button says to a screen reader: all that the tip shows. */
function said(day: Day): string {
  const files = filesOf(day.media);
  const counts = `${longDate(day.date)}: ${countsOf(day)}${files ? `, with ${files}` : ""}`;
  if (day.level === 0) return counts;
  const { name, people } = toneOf(day);
  return `${counts}. ${name}${people ? `: ${people}` : ""}`;
}

function longDate(date: Date): string {
  return date.toLocaleDateString(undefined, {
    weekday: "long",
    month: "long",
    day: "numeric",
    year: "numeric",
  });
}

/**
 * Every day is a button, but only one is a tab stop; arrows move from it. The
 * leaf inside moves in the breeze (breeze.ts); the button never does, so what
 * you point at stays under the pointer.
 */
const Days = React.memo(function Days({
  days,
  near,
  onShow,
  onHide,
}: {
  days: Day[];
  /** The status being read about: its days stay, the others step back. */
  near: DayTone | "too_early" | undefined;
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
  const grid = React.useRef<HTMLDivElement>(null);
  const skipped = days[0]?.date.getDay() ?? 0;
  const weeks = weeksOf(days);
  const holds = React.useMemo(() => days.map(holdOf), [days]);
  const { puff } = useBreeze(grid, holds, skipped, weeks);
  // A day says what it was once the cursor settles on it, so sweeping through
  // the leaves isn't a flicker of cards.
  const settling = React.useRef<number | undefined>(undefined);
  const unsettle = () => {
    window.clearTimeout(settling.current);
    settling.current = undefined;
  };
  React.useEffect(() => () => window.clearTimeout(settling.current), []);
  return (
    <div
      ref={grid}
      role="group"
      aria-label="Days. Arrow keys move between them."
      data-near={near}
      className="leaf-days grid grid-flow-col"
      style={{ gridTemplateColumns: `repeat(${weeks}, minmax(0, 1fr))` }}
      onPointerOver={(event) => {
        if (event.pointerType !== "mouse") return;
        // Already on to the next: what the last one said is out of date.
        if (settling.current !== undefined) onHide();
        unsettle();
        const { target } = event;
        settling.current = window.setTimeout(() => {
          settling.current = undefined;
          show(target);
        }, SETTLE_MS);
      }}
      onPointerLeave={(event) => {
        if (event.pointerType !== "mouse") return;
        unsettle();
        onHide();
      }}
      // A finger drawn through the leaves isn't reading a day.
      onTouchMove={onHide}
      onClick={(event) => {
        unsettle();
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
        unsettle();
        if (event.key === "Escape") return onHide();
        const by = MOVES[event.key];
        if (by === undefined) return;
        event.preventDefault();
        const next = current + by;
        if (next < 0 || next >= days.length) return;
        setStop(next);
        puff(skipped + next, Math.sign(by) * Number(by % 7 === 0), Math.sign(by) * Number(by % 7 !== 0));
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
          data-tone={day.tone ?? undefined}
          aria-label={said(day)}
          // The first day sits on its own weekday; the rest follow it.
          style={index === 0 ? { gridRowStart: skipped + 1 } : undefined}
          className="min-w-0 rounded-lg px-px py-[2px] hover:bg-white/70 focus-visible:bg-white/70 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          <span className="pointer-events-none block h-full w-full">
            <Mark level={day.level} tone={day.tone} call={day.calls > 0} lie={lieOf(day)} />
          </span>
        </button>
      ))}
    </div>
  );
});

/** The small graph's days keep no room inside them: the leaves fill them. */
const NO_PAD: Pad = { x: 0, y: 0 };

/**
 * The same 90 days at a glance, small enough that what needs you still shows
 * on a phone. Only a picture: the button around it opens the full graph, where
 * each day can be read.
 */
const SmallDays = React.memo(function SmallDays({ days }: { days: Day[] }) {
  const grid = React.useRef<HTMLSpanElement>(null);
  const skipped = days[0]?.date.getDay() ?? 0;
  const weeks = weeksOf(days);
  const holds = React.useMemo(() => days.map(holdOf), [days]);
  useBreeze(grid, holds, skipped, weeks, NO_PAD);
  return (
    <span
      ref={grid}
      aria-hidden="true"
      data-testid="activity-small"
      className="leaf-small grid shrink-0 grid-flow-col"
      style={{ gridTemplateColumns: `repeat(${weeks}, var(--leaf-small-width))` }}
    >
      {days.map((day, index) => (
        <span
          key={index}
          data-day={index}
          data-level={day.level}
          data-tone={day.tone ?? undefined}
          style={index === 0 ? { gridRowStart: skipped + 1 } : undefined}
          className="block"
        >
          <span className="pointer-events-none block h-full w-full">
            <Mark level={day.level} tone={day.tone} call={day.calls > 0} lie={lieOf(day)} />
          </span>
        </span>
      ))}
    </span>
  );
});

/** What a day was, and with it the key: what its leaf's shape and size mean. */
function DayTip({ day }: { day: Day }) {
  const { name, people } = toneOf(day);
  const files = filesOf(day.media);
  return (
    <>
      <span className="block text-xs text-[#4A5148]">{longDate(day.date)}</span>
      {day.level > 0 && (
        <span className="mt-1 block font-serif text-lg font-semibold leading-snug">{name}</span>
      )}
      {people && <span className="block text-xs text-[#4A5148]">{people}</span>}
      <span className="mt-1 flex items-center gap-1.5 text-sm font-medium">
        {countsOf(day)}
        {day.calls > 0 && (
          <span className="h-2.5 w-2.5 rounded-full" style={{ background: GOLD }} />
        )}
      </span>
      {files && <span className="block text-xs text-[#4A5148]">With {files}</span>}
      {day.level > 0 && (
        <span className="mt-2.5 block border-t border-[#CBD7C3] pt-2.5 text-[11px] leading-tight text-[#4A5148]">
          <span className="flex justify-between gap-1">
            {TONES.map(({ tone, name: label }) => (
              <span
                key={tone}
                className={cn(
                  "flex flex-col items-center gap-1 whitespace-nowrap rounded-lg px-1.5 py-1.5",
                  tone === day.tone && "bg-white font-semibold text-foreground",
                )}
              >
                <span className="h-4 w-6">
                  <Mark level={4} tone={tone} />
                </span>
                {label}
              </span>
            ))}
          </span>
          <span className="mt-1.5 block">The bigger it is, the more in touch.</span>
        </span>
      )}
    </>
  );
}

const BAND = "border-y border-[#CBD7C3] bg-[#E1E9DA]";

/**
 * Home's graph: the past 90 days a day at a time, laid out like GitHub's
 * contribution graph, right across the screen, and cut from the same paper as
 * the wreaths on People, flowers and all. A leaf's colour and shape are how things stood with
 * the people you were in touch with that day, on average; its size is how many
 * messages and calls there were; a gold berry marks a call. Both come from
 * what Diadi kept (core/activity.py), so with no history there is no graph.
 *
 * At rest it is only leaves and flowers. The months and weekdays show while you're on it,
 * and the key is part of what a day says. A cursor or a finger drawn through it
 * stirs the leaves (breeze.ts), and the day it settles on brings forward the
 * others that stood the same.
 *
 * With `small`, a graph with days starts as a strip of small leaves, so it can
 * sit above what needs you; tapping it opens the full graph in its place, and
 * tapping its title again closes it. With no days it says so in full, as ever.
 */
export function ActivityGraph({ small = false }: { small?: boolean }) {
  const [open, setOpen] = React.useState(false);
  const { data: link } = useQuery({
    queryKey: ["whatsapp-link"],
    queryFn: getWhatsAppLink,
    retry: false,
  });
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

  const [tip, setTip] = React.useState<{
    index: number;
    top: number;
    left: number;
    below: boolean;
  } | null>(null);
  const show = React.useCallback((index: number, cell: HTMLElement) => {
    const box = cell.getBoundingClientRect();
    // Kept clear of the window's edges: the tip is 18.5rem wide, and goes under
    // the day where there's no room above it.
    const left = Math.min(Math.max(box.left + box.width / 2, 156), window.innerWidth - 156);
    const below = box.top < 250;
    setTip({ index, top: below ? box.bottom + 6 : box.top - 6, left, below });
  }, []);
  const hide = React.useCallback(() => setTip(null), []);
  // The tip is placed against the window, so it goes when anything scrolls.
  const shown = tip !== null;
  React.useEffect(() => {
    if (!shown) return;
    window.addEventListener("scroll", hide, true);
    return () => window.removeEventListener("scroll", hide, true);
  }, [shown, hide]);

  // On the narrowest phones the weeks don't all fit: start at today and scroll back.
  const scroller = React.useRef<HTMLDivElement>(null);
  const drawn = active.length > 0;
  const folded = small && drawn;
  const full = drawn && (!small || open);
  React.useLayoutEffect(() => {
    if (full && scroller.current) scroller.current.scrollLeft = scroller.current.scrollWidth;
  }, [full]);
  // Closed, nothing is left to say about a day.
  React.useEffect(() => {
    if (!full) setTip(null);
  }, [full]);

  if (isLoading) {
    return small ? (
      <div className={cn(BAND, "py-3 md:py-4")} aria-busy="true">
        <div className="page-wide mx-auto px-6 md:px-10">
          <span className="leaf-small block w-[calc(14*var(--leaf-small-width))]" />
        </div>
      </div>
    ) : (
      <div className={cn(BAND, "py-7 lg:py-8")} aria-busy="true">
        <div className="px-3 md:px-10">
          <div className="leaf-field">
            <div className="leaf-days grid" />
          </div>
        </div>
      </div>
    );
  }
  if (error && !data) {
    return (
      <div className="page-wide mx-auto px-6 md:px-10">
        <InlineErrorFallback message={parseError(error).message} onRetry={() => refetch()} />
      </div>
    );
  }

  const day = tip ? days[tip.index] : undefined;
  const axis = cn(
    "text-[11px] leading-none text-[#4A5148] transition-opacity duration-150 motion-reduce:transition-none",
    // Going from one day to the next, they stay.
    shown ? "opacity-100" : "opacity-0 delay-200",
  );
  return (
    <section
      aria-labelledby="activity-title"
      data-testid="activity-graph"
      className={cn(
        BAND,
        !drawn ? "py-5 lg:py-6" : !folded ? "py-7 lg:py-8" : open ? "pb-7 pt-2 lg:pb-8" : "py-2 md:py-3",
      )}
    >
      {folded ? (
        <h2 id="activity-title" className="page-wide mx-auto px-3 md:px-7">
          <button
            type="button"
            aria-expanded={open}
            aria-controls={open ? "activity-days" : undefined}
            data-breeze=""
            onClick={() => setOpen((was) => !was)}
            className="flex min-h-11 w-full items-center gap-4 rounded-xl px-3 py-1.5 text-left hover:bg-white/50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          >
            {!open && <SmallDays days={days} />}
            <span className="flex min-w-0 flex-col">
              <span className="text-balance font-serif text-[17px] font-semibold leading-tight md:text-lg">
                Your past 90 days
              </span>
              <span
                aria-hidden="true"
                className="mt-0.5 flex items-center gap-1 whitespace-nowrap text-xs font-semibold text-[#2C5640]"
              >
                {open ? "Show less" : "Show each day"}
                <ChevronDown
                  className={cn(
                    "h-3.5 w-3.5 transition-transform duration-200 motion-reduce:transition-none",
                    open && "rotate-180",
                  )}
                />
              </span>
            </span>
          </button>
        </h2>
      ) : (
        <h2
          id="activity-title"
          className={
            drawn
              ? "sr-only"
              : "page-wide mx-auto text-balance px-6 font-serif text-[22px] font-semibold leading-snug md:px-10 lg:text-2xl"
          }
        >
          {drawn ? "Your past 90 days" : "No messages or calls in the past 90 days"}
        </h2>
      )}
      {!drawn && (
        <div className="page-wide mx-auto px-6 md:px-10">
          <p className="mt-1.5 max-w-[60ch] text-sm text-[#4A5148]">
            Each day you’re in touch with someone shows here as a leaf, from the chats you bring
            in and the calls you have.
          </p>
          <Link
            // Linking is the owner's; anyone else adds a chat on a person's page.
            href={link?.can_link ? "/account#whatsapp" : "/partners"}
            className="mt-2 inline-flex min-h-11 items-center gap-1.5 rounded text-sm font-semibold text-[#2C5640] hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          >
            Bring in a chat
            <ArrowRight className="h-4 w-4" aria-hidden="true" />
          </Link>
        </div>
      )}
      {full && (
        // The months sit in the space above the leaves, which is as deep as the
        // space below them, so with the months gone the leaves are in the middle.
        // Opened from the small graph, they sit under its title instead.
        <div
          ref={scroller}
          id="activity-days"
          data-breeze=""
          className={cn(
            "-mb-7 overflow-x-auto overscroll-x-contain px-3 py-7 [scrollbar-width:none] min-[360px]:[touch-action:pan-y_pinch-zoom] md:px-10 lg:-mb-8 lg:py-8",
            !small && "-mt-7 lg:-mt-8",
          )}
        >
          <div className="leaf-field relative min-w-[336px]">
            <div
              aria-hidden="true"
              data-testid="activity-axis"
              className={cn("absolute inset-x-0 -top-5 h-5", axis)}
            >
              {months.map(({ week, name }) => (
                <span
                  key={week}
                  className="absolute top-1 text-center"
                  style={{ left: `${(week / weeks) * 100}%`, width: `${100 / weeks}%` }}
                >
                  {name}
                </span>
              ))}
            </div>
            <div
              aria-hidden="true"
              className={cn("absolute inset-y-0 -left-10 hidden w-10 grid-rows-7 md:grid", axis)}
            >
              {["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"].map((name) => (
                <span key={name} className="flex items-center justify-center">
                  {name}
                </span>
              ))}
            </div>
            <Days
              days={days}
              near={day && day.level > 0 ? day.tone ?? "too_early" : undefined}
              onShow={show}
              onHide={hide}
            />
          </div>
        </div>
      )}

      {tip && day && (
        <div
          // Each day's button says the same to a screen reader.
          aria-hidden="true"
          data-testid="activity-day"
          style={{ top: tip.top, left: tip.left }}
          className={cn(
            "pointer-events-none fixed z-50 -translate-x-1/2 rounded-2xl border border-[#CBD7C3] bg-[#F8F6F2] px-4 py-3 text-foreground shadow-elevated",
            day.level > 0 ? "w-[18.5rem]" : "w-max",
            !tip.below && "-translate-y-full",
          )}
        >
          <DayTip day={day} />
        </div>
      )}
    </section>
  );
}
