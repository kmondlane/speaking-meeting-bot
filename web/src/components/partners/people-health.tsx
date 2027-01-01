"use client";

import * as React from "react";
import { ChevronLeft } from "lucide-react";
import { cn } from "@/lib/utils";
import type { HealthStatus, PartnerSummary } from "@/lib/api/types";
import { bunch, BUNCH } from "./bunch";
import { RELATIONSHIP_TAGS } from "./relationship";
import { useRingBreeze } from "./ring-breeze";
import { spot, wreath, type Shape } from "./wreath";

const STATUSES: HealthStatus[] = ["flourishing", "steady", "needs_care", "strained", "too_early"];
/** What someone is counted under: their status, or a chat Diadi can't check. */
type Standing = HealthStatus | "unchecked";
export const STATUS_WORDS: Record<Standing, string> = {
  flourishing: "Flourishing",
  steady: "Steady",
  needs_care: "Needs care",
  strained: "Strained",
  too_early: "Too early to tell",
  not_shown: "Needs a look",
  unchecked: "Can't check yet",
};

/** What to count someone under. A chat Diadi can't check comes as "too early"
 * with words of its own (core/health.py), and isn't early days. */
function statusOf({ health }: PartnerSummary): Standing {
  return health.label === STATUS_WORDS.unchecked ? "unchecked" : health.status;
}

/**
 * How many circles sit side by side on a phone and a tablet, by how many
 * there are, so none is left alone in a row: four are two and two, five are
 * three and two. From a laptop up they're all in one row. Two to a row have
 * room to be bigger, so on the narrowest phones five and six sit that way
 * too, where a third would run its words into the next.
 */
function rowsOf(circles: number): { width: string; size: string; name: string; mix: string } {
  const big = "max-w-[176px] md:max-w-[190px]";
  const two = {
    size: big,
    name: "text-[13px] leading-4 min-[380px]:text-sm min-[380px]:leading-[18px]",
    mix: "text-xs",
  };
  const three = {
    size: "max-w-[176px] min-[380px]:max-w-[150px] md:max-w-[190px]",
    name: "min-[380px]:text-[11.5px] min-[380px]:leading-[15px] md:text-[13px] md:leading-4",
    mix: "min-[380px]:text-xs",
  };
  const small = "min-[360px]:text-[10px] min-[360px]:leading-[13px]";
  if (circles === 1) return { width: "w-full", ...two };
  if (circles === 2) return { width: "w-1/2", ...two };
  if (circles === 3) {
    return {
      width: "w-1/3",
      size: three.size,
      name: `text-[10px] leading-[13px] tracking-[-0.04em] min-[360px]:tracking-[-0.02em] ${three.name}`,
      mix: `text-[10px] min-[360px]:text-[11px] ${three.mix}`,
    };
  }
  if (circles === 4) {
    return { width: "w-1/2 md:w-1/4", ...two, name: `${two.name} md:text-xs md:leading-4` };
  }
  if (circles === 5) {
    return {
      width: "w-1/2 min-[360px]:w-1/3",
      size: three.size,
      name: `text-[13px] leading-4 ${small} ${three.name}`,
      mix: `text-xs min-[360px]:text-[11px] ${three.mix}`,
    };
  }
  return {
    width: "w-1/2 min-[380px]:w-1/3",
    size: three.size,
    name: `text-[13px] leading-4 ${three.name}`,
    mix: "text-xs",
  };
}

/** People with no relationship type yet, or only one in your own words. */
export const EVERYONE_ELSE = "Everyone else";
const TYPES = ["Life Partner", "Co-Parent", "Family", "Friend", "Professional"].filter((type) =>
  RELATIONSHIP_TAGS.includes(type),
);

/** Every circle there can be, in the order they are shown. */
export const CIRCLES = [...TYPES, EVERYONE_ELSE];

/** Every circle someone belongs in: a co-parent can be family too. */
export function circlesOf(partner: Pick<PartnerSummary, "tags">): string[] {
  const own = partner.tags.map((tag) => tag.trim().toLowerCase());
  const types = TYPES.filter((type) => own.includes(type.toLowerCase()));
  return types.length > 0 ? types : [EVERYONE_ELSE];
}

/**
 * The circles to draw: only the kinds of relationship someone is in, so a
 * type nobody has doesn't show (nor its filter). Someone with two types is
 * in both. When nobody has a type yet, everyone is in the one circle, and
 * it is called "Everyone", since there is no one else to set them apart from.
 */
export function circlesFor(
  partners: PartnerSummary[],
): { name: string; label: string; people: PartnerSummary[] }[] {
  const all = CIRCLES
    .map((name) => ({
      name,
      label: name,
      people: partners.filter((p) => circlesOf(p).includes(name)),
    }))
    .filter(({ people }) => people.length > 0);
  const only = all.length === 1 ? all[0] : undefined;
  if (only && only.name === EVERYONE_ELSE) return [{ ...only, label: "Everyone" }];
  return all;
}

export interface PeopleFilter {
  circle: string | null;
  status: HealthStatus | null;
}

export function matches(partner: PartnerSummary, { circle, status }: PeopleFilter): boolean {
  return (
    (!circle || circlesOf(partner).includes(circle)) &&
    (!status || statusOf(partner) === status)
  );
}

export const EVERYONE: PeopleFilter = { circle: null, status: null };

export function narrowed({ circle, status }: PeopleFilter): boolean {
  return circle !== null || status !== null;
}

/**
 * What a list under the wreath is showing: "Family", "Family: strained". The
 * circle goes by the name the wreath gives it, from `partners`.
 */
export function listTitle(
  { circle, status }: PeopleFilter,
  everyone: string,
  partners: PartnerSummary[] = [],
): string {
  const name = circle && (circlesFor(partners).find((c) => c.name === circle)?.label ?? circle);
  if (name && status) return `${name}: ${STATUS_WORDS[status].toLowerCase()}`;
  return name || (status ? STATUS_WORDS[status] : everyone);
}

/** ["Steady"], or ["1 steady", "1 strained"]: the mix, never just the worst. */
function mixOf(people: PartnerSummary[]): string[] {
  if (people.length === 0) return ["No one yet"];
  const only = people.length === 1 ? people[0] : undefined;
  if (only) return [STATUS_WORDS[statusOf(only)]];
  // Who needs a look comes first. A chat Diadi can't check is counted too, so
  // a circle is never left blank.
  return (["not_shown", ...STATUSES, "unchecked"] as const).map((status) => ({
    status,
    count: people.filter((p) => statusOf(p) === status).length,
  }))
    .filter(({ count }) => count > 0)
    .map(({ status, count }) => `${count} ${STATUS_WORDS[status].toLowerCase()}`);
}

/** The mix under or inside a circle. A count and its status never split. */
function Mix({ people }: { people: PartnerSummary[] }) {
  const parts = mixOf(people);
  const stacked = parts.length > 2;
  return (
    <>
      {parts.map((part, i) => (
        <React.Fragment key={part}>
          <span className={cn("block whitespace-nowrap", !stacked && "lg:inline-block")}>
            {part}
            {!stacked && i < parts.length - 1 && <span className="hidden lg:inline">,</span>}
          </span>{" "}
        </React.Fragment>
      ))}
    </>
  );
}

/** "Sam", "Sam and Ana", "4 people". */
function naming(people: PartnerSummary[]): string {
  if (people.length > 2) return `${people.length} people`;
  return people.map((p) => p.name).join(" and ");
}

/** Who to look at first: "Ana needs a look. Dev is strained. Ben needs care." */
function headline(partners: PartnerSummary[]): string[] {
  const having = (status: HealthStatus) => partners.filter((p) => statusOf(p) === status);
  const look = having("not_shown");
  const strained = having("strained");
  const care = having("needs_care");
  const flourishing = having("flourishing");
  const steady = having("steady");
  const early = having("too_early");
  const everyone = partners.length > 2 ? "everyone" : naming(partners);
  const sentences: string[] = [];
  if (look.length > 0) {
    sentences.push(`${naming(look)} ${look.length === 1 ? "needs" : "need"} a look.`);
  }
  if (strained.length > 0) {
    sentences.push(`${naming(strained)} ${strained.length === 1 ? "is" : "are"} strained.`);
  }
  if (care.length > 0) {
    // "6 people are strained. 6 need care."
    const who = strained.length > 2 && care.length > 2 ? care.length : naming(care);
    sentences.push(`${who} ${care.length === 1 ? "needs" : "need"} care.`);
  }
  if (sentences.length > 0) return sentences;
  // "The rest" and "everyone" only when that is what they are: someone with
  // no status isn't early days, nor steady.
  const withRest = (people: PartnerSummary[], said: number) =>
    people.length > 0 && said + people.length === partners.length ? "the rest" : naming(people);
  const tooEarly = (said: number) =>
    early.length > 0 ? [`It’s too early to tell with ${withRest(early, said)}.`] : [];
  if (flourishing.length > 0) {
    if (flourishing.length === partners.length) return [`Things are flourishing with ${everyone}.`];
    const first = `Things are flourishing with ${naming(flourishing)}.`;
    if (steady.length === 0) return [first, ...tooEarly(flourishing.length)];
    const rest = flourishing.length + steady.length === partners.length && steady.length > 2;
    return [first, `Steady with ${rest ? "everyone else" : naming(steady)}.`];
  }
  if (steady.length === partners.length) return [`Things are steady with ${everyone}.`];
  if (steady.length > 0) {
    return [`Things are steady with ${naming(steady)}.`, ...tooEarly(steady.length)];
  }
  if (early.length === 0) return ["How things stand with each person"];
  return [`It’s early days with ${early.length === partners.length ? everyone : naming(early)}.`];
}

/** A circle's name, a word to a line, to stay clear of the leaves. */
function Name({ children }: { children: string }) {
  return (
    <>
      {children.split(" ").map((word) => (
        <React.Fragment key={word}>
          <span>{word}</span>{" "}
        </React.Fragment>
      ))}
    </>
  );
}

function Paths({ shapes }: { shapes: Shape[] }) {
  return (
    <>
      {shapes.map((shape, i) => (
        <path
          key={i}
          d={shape.d}
          fill={shape.fill}
          stroke={shape.stroke}
          strokeWidth={shape.strokeWidth}
          strokeLinejoin="round"
        />
      ))}
    </>
  );
}

/**
 * One circle: a stretch of wreath per person, on a round of lighter paper.
 * `children` sits in the middle. People the filter leaves out fade, and the
 * ones it finds get their initial when there's room: outside the leaves in
 * the big open circle, or in a gap the leaves leave in a small one.
 */
const Wreath = React.memo(function Wreath({
  people,
  found,
  initials = false,
  big = false,
  children,
}: {
  people: PartnerSummary[];
  found: (partner: PartnerSummary) => boolean;
  initials?: boolean;
  big?: boolean;
  children: React.ReactNode;
}) {
  const lettered = initials && people.length <= (big ? 20 : 4);
  const sprigs = React.useMemo(
    () =>
      wreath(
        people.map((p) => ({ id: p.id, status: p.health.status })),
        big ? 7 : 4,
        lettered && !big,
      ),
    [people, big, lettered],
  );
  return (
    <span className="relative flex aspect-square w-full items-center justify-center">
      <svg
        viewBox="0 0 200 200"
        aria-hidden="true"
        data-ring=""
        className="pointer-events-none absolute inset-0 h-full w-full overflow-visible"
      >
        {people.length > 0 ? (
          <circle cx="100" cy="100" r="72" fill="#F8F6F2" />
        ) : (
          <circle cx="100" cy="100" r="72" fill="none" stroke="#A9B8A1" strokeWidth="1.5" />
        )}
        {sprigs.map((sprig, i) => (
          <g
            key={people[i]!.id}
            data-sprig=""
            className="transition-opacity duration-200 motion-reduce:transition-none"
            opacity={found(people[i]!) ? 1 : 0.2}
          >
            {/* One shadow in all: where two leaves overlap it's no darker. */}
            <g transform="translate(0.8 1.8)" fill="#1C2A22" opacity="0.16">
              <path d={sprig.twig.d} />
              {sprig.parts.map((part, j) => (
                <path key={j} data-shade="" d={part.shadow} />
              ))}
            </g>
            <Paths shapes={[sprig.twig]} />
            {sprig.parts.map(({ at, heading, shapes }, j) => (
              <g key={j} data-leaf={[...at, ...(heading === null ? [] : [heading])].join(" ")}>
                <Paths shapes={shapes} />
              </g>
            ))}
          </g>
        ))}
      </svg>
      <span className="relative w-[66%] text-center">{children}</span>
      {lettered &&
        sprigs.map((sprig, i) =>
          found(people[i]!) ? (
            <span
              key={people[i]!.id}
              aria-hidden="true"
              className={cn(
                "absolute flex aspect-square -translate-x-1/2 -translate-y-1/2 items-center justify-center rounded-full border border-[#4B4A38] bg-card font-serif font-semibold leading-none",
                big ? "w-[11.5%] text-sm" : "w-[16%] text-[11px] lg:text-sm",
              )}
              style={spot(sprig.middle, big ? 113 : 89)}
            >
              {(people[i]!.name.trim().charAt(0) || "?").toUpperCase()}
            </span>
          ) : null,
        )}
    </span>
  );
});

/**
 * How things are with everyone at a glance, above the list it filters: a
 * wreath for each kind of relationship, and the statuses people have. Picking a
 * circle opens it (it grows on a phone, and stays in its row on a wide
 * screen); picking a status finds everyone who has it. Statuses are words,
 * never a score.
 */
export function PeopleHealth({
  partners,
  filter,
  onFilter,
}: {
  partners: PartnerSummary[];
  filter: PeopleFilter;
  onFilter: (filter: PeopleFilter) => void;
}) {
  const { circle, status } = filter;
  const circles = React.useMemo(() => circlesFor(partners), [partners]);
  const open = circles.find(({ name }) => name === circle);
  // The people fetched again (someone added, or retagged) and the circle
  // that was picked has nobody in it now: it's gone, so show everyone.
  const gone = circle !== null && !open;
  React.useEffect(() => {
    if (gone) onFilter({ ...filter, circle: null });
  }, [gone, filter, onFilter]);
  const found = React.useCallback(
    (partner: PartnerSummary) => !status || statusOf(partner) === status,
    [status],
  );
  const inScope = open ? open.people : partners;
  const rows = rowsOf(circles.length);

  // The leaves bend as the cursor or a finger goes through a circle, as on
  // Home. The buttons they're in stay put, so a click lands where it was aimed.
  const section = React.useRef<HTMLElement>(null);
  const breeze = useRingBreeze(section, [circles, circle, status]);

  // On a phone the circle you tapped gives way to the open one, so focus
  // follows: to the way back, and then to the circle you came from.
  const back = React.useRef<HTMLButtonElement>(null);
  const tiles = React.useRef<Record<string, HTMLButtonElement | null>>({});
  const move = (next: string | null) => {
    const from = circle;
    onFilter({ ...filter, circle: next });
    requestAnimationFrame(() => {
      if (next) back.current?.focus({ preventScroll: true });
      else if (from) tiles.current[from]?.focus({ preventScroll: true });
    });
  };

  return (
    <section
      ref={section}
      aria-labelledby="people-health-title"
      data-testid="people-health"
      className="overflow-hidden rounded-[24px] border border-[#CBD7C3] bg-[var(--wreath-paper)] shadow-card"
      style={{ "--wreath-paper": "#E1E9DA" } as React.CSSProperties}
    >
      <div className="lg:px-7 lg:pt-6">
        <div className={cn("px-5 pt-5 lg:block lg:p-0", open && "sr-only lg:not-sr-only")}>
          <h2
            id="people-health-title"
            className="max-w-[26ch] text-balance lg:max-w-none font-serif text-[22px] font-semibold leading-snug lg:text-2xl"
          >
            {headline(partners).map((sentence) => (
              // When it wraps, a new sentence starts a new line.
              <React.Fragment key={sentence}>
                <span className="inline-block">{sentence}</span>{" "}
              </React.Fragment>
            ))}
          </h2>
        </div>
        <Statuses
          className="hidden lg:mt-3 lg:flex"
          people={inScope}
          status={status}
          onPick={(next) => onFilter({ ...filter, status: next })}
        />
      </div>

      {open && (
        <div className="px-5 pt-2 lg:hidden">
          <button
            ref={back}
            type="button"
            onClick={() => move(null)}
            className="-ml-1 inline-flex min-h-11 items-center gap-1 rounded-full pr-3 text-sm font-semibold text-[#2C5640] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          >
            <ChevronLeft className="h-4 w-4" aria-hidden="true" />
            All circles
          </button>
          <div className="mx-auto mb-7 mt-5 w-56 [touch-action:pan-y_pinch-zoom] duration-200 animate-in fade-in zoom-in-90 motion-reduce:animate-none">
            <Wreath people={open.people} found={found} initials big>
              <span className="flex flex-col items-center font-serif text-2xl font-semibold leading-tight">
                <Name>{open.label}</Name>
              </span>
              {/* A longer mix doesn't fit in the ring; the statuses below count it. */}
              {mixOf(open.people).length <= 2 && (
                <span className="mx-auto mt-1 block text-[13px] leading-[18px] text-[#4A5148]">
                  <Mix people={open.people} />
                </span>
              )}
            </Wreath>
          </div>
        </div>
      )}

      <ul
        aria-label="Circles"
        className={cn(
          "flex-wrap justify-center gap-y-3 px-1 pt-5 min-[360px]:px-2 [touch-action:pan-y_pinch-zoom] lg:flex lg:flex-nowrap lg:gap-2 lg:px-5 lg:pb-5",
          open ? "hidden" : "flex",
        )}
      >
        {circles.map(({ name, label, people }) => {
          const on = circle === name;
          const faded = (circle !== null && !on) || (status !== null && !people.some(found));
          const body = (
            <>
              <span className={cn("mx-auto block w-full p-0.5 lg:max-w-[190px] lg:p-1.5", rows.size)}>
                <Wreath
                  people={people}
                  found={faded ? nobody : found}
                  initials={!faded && (on || status !== null)}
                >
                  <span
                    className={cn(
                      "flex flex-col items-center whitespace-nowrap font-bold tracking-[-0.02em] xl:font-serif xl:font-semibold xl:tracking-normal",
                      rows.name,
                      // Six names have less room each than five.
                      circles.length > 5
                        ? "lg:text-[11.5px] lg:leading-[15px] xl:text-[15px] xl:leading-5"
                        : "lg:text-[13px] lg:leading-[15px] xl:text-lg xl:leading-tight",
                      faded && "text-[#566052]",
                      "underline decoration-[#2C5640]/50 decoration-1 underline-offset-4",
                    )}
                  >
                    <Name>{label}</Name>
                  </span>
                </Wreath>
              </span>
              <span
                className={cn(
                  "mt-3 block w-full text-balance text-center leading-4 text-[#4A5148] min-[380px]:px-1 lg:text-sm lg:leading-5",
                  rows.mix,
                )}
              >
                <Mix people={people} />
              </span>
            </>
          );
          return (
            <li key={name} className={cn("min-w-0 lg:w-auto lg:flex-1 lg:basis-0", rows.width)}>
              <button
                ref={(element) => {
                  tiles.current[name] = element;
                }}
                type="button"
                aria-pressed={on}
                aria-label={`${label}: ${mixOf(people).join(", ").toLowerCase()}`}
                onClick={() => move(on ? null : name)}
                onFocus={(event) => {
                  if (event.target.matches(":focus-visible")) breeze.stir(event.target);
                }}
                className={cn(
                  "flex h-full w-full flex-col rounded-[20px] pb-2 transition-colors duration-200 hover:bg-white/40 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring",
                  on && "bg-white/60 hover:bg-white/60",
                )}
              >
                {body}
              </button>
            </li>
          );
        })}
      </ul>

      <Statuses
        className="flex justify-center gap-1 px-3 pt-4 lg:hidden"
        people={inScope}
        status={status}
        onPick={(next) => onFilter({ ...filter, status: next })}
      />
    </section>
  );
}

const nobody = () => false;

/** Holding a finger this long says what a bunch is, without picking it. */
const HOLD_MS = 400;

/**
 * The statuses someone has, each a bunch of its own plant that is as big as
 * the number of people in it. Its name and number show for the one under the
 * cursor or reached with the keyboard, for one held on a phone, and otherwise
 * for the one picked. A status nobody has isn't offered, unless it's the one
 * picked: then it stays, to be let go of.
 */
function Statuses({
  people,
  status,
  onPick,
  className,
}: {
  people: PartnerSummary[];
  status: HealthStatus | null;
  onPick: (status: HealthStatus | null) => void;
  className?: string;
}) {
  // Apart, so that moving the cursor away doesn't take the name from the one
  // the keyboard is on, nor a click elsewhere from the one under the cursor.
  const [near, setNear] = React.useState<HealthStatus | null>(null);
  const [focused, setFocused] = React.useState<HealthStatus | null>(null);
  const hold = React.useRef<{ timer?: number; held: boolean }>({ held: false });
  React.useEffect(() => {
    const { current } = hold;
    return () => window.clearTimeout(current.timer);
  }, []);
  const offered = STATUSES.map((value) => ({
    value,
    // Counted as the list under it is: a chat Diadi can't check isn't early days.
    count: people.filter((p) => statusOf(p) === value).length,
  })).filter(({ value, count }) => count > 0 || status === value);
  if (offered.length === 0) return null;
  const named = [near, focused].find((it) => offered.some(({ value }) => value === it)) ?? status;
  const leave = () => {
    window.clearTimeout(hold.current.timer);
    setNear(null);
  };
  return (
    // The room under the bunches is for the name, so nothing moves for it.
    <div role="group" aria-label="Filter by status" className={cn("pb-8 lg:gap-2 lg:pb-7", className)}>
      {offered.map(({ value, count }, i) => {
        const on = status === value;
        // With three or more, a long name is wider than the room beside it.
        const crowded = offered.length > 2;
        return (
          <button
            key={value}
            type="button"
            aria-pressed={on}
            aria-label={`${STATUS_WORDS[value]}, ${count}`}
            onPointerEnter={(event) => {
              if (event.pointerType !== "touch") setNear(value);
            }}
            onPointerDown={(event) => {
              window.clearTimeout(hold.current.timer);
              hold.current.held = false;
              if (event.pointerType !== "touch") return;
              hold.current.timer = window.setTimeout(() => {
                hold.current.held = true;
                setNear(value);
              }, HOLD_MS);
            }}
            onPointerUp={(event) => {
              if (event.pointerType === "touch") leave();
            }}
            onPointerLeave={leave}
            onPointerCancel={leave}
            onContextMenu={(event) => {
              if (hold.current.held) event.preventDefault();
            }}
            onFocus={(event) => {
              if (event.target.matches(":focus-visible")) setFocused(value);
            }}
            onBlur={() => setFocused(null)}
            onClick={(event) => {
              // Letting go after a hold isn't a tap. A key press has no detail.
              if (hold.current.held && event.detail > 0) return;
              onPick(on ? null : value);
            }}
            className={cn(
              "relative min-h-11 min-w-0 max-w-[104px] flex-1 touch-manipulation select-none rounded-[18px] border-[1.5px] px-0.5 py-1.5 transition-colors duration-200 [-webkit-touch-callout:none] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring motion-reduce:transition-none lg:w-[104px] lg:flex-none lg:px-1.5",
              on ? "border-[#2C5640] bg-card" : "border-transparent [@media(hover:hover)]:hover:bg-white/40",
            )}
            style={on ? ({ "--wreath-paper": "hsl(var(--card))" } as React.CSSProperties) : undefined}
          >
            <svg
              viewBox={`0 0 ${BUNCH.width} ${BUNCH.height}`}
              aria-hidden="true"
              className={cn("block h-auto w-full overflow-visible", count === 0 && "opacity-40")}
            >
              <Bunch status={value} people={Math.max(1, count)} />
            </svg>
            {named === value && (
              <span
                aria-hidden="true"
                className={cn(
                  "pointer-events-none absolute top-full mt-1 whitespace-nowrap text-[13px] font-semibold leading-5 lg:text-sm lg:leading-5",
                  // At either end it stays inside the card.
                  crowded && i === 0
                    ? "left-0"
                    : crowded && i === offered.length - 1
                      ? "right-0"
                      : "left-1/2 -translate-x-1/2",
                )}
              >
                {STATUS_WORDS[value]}, <span className="tabular-nums">{count}</span>
              </span>
            )}
          </button>
        );
      })}
    </div>
  );
}

const Bunch = React.memo(function Bunch({
  status,
  people,
}: {
  status: HealthStatus;
  people: number;
}) {
  return <Paths shapes={bunch(status, people)} />;
});
