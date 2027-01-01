import type { HealthStatus } from "@/lib/api/types";
import {
  around,
  bud,
  flower,
  INK,
  leaf,
  PAPER,
  seeded,
  spine,
  step,
  TWIG,
  type Point,
  type Shape,
} from "./wreath";

/** The box a bunch is drawn in. Every bunch has the same scale. */
export const BUNCH = { width: 100, height: 106 };

/** Up to this many people, it's a stem each. */
const EACH = 40;
/** From here on a bunch can't get any fuller. */
const MOST = 400;

/**
 * How many stems to draw. Past 40 people the stems grow by the square root:
 * 99 people get 63 and 400 get 126, so more is always more, and it can still
 * be read. The number itself is on the button.
 */
export function stemsFor(people: number): number {
  return people <= EACH ? people : Math.round(Math.sqrt(EACH * Math.min(people, MOST)));
}

/** Where they're tied. */
const TIE: [x: number, y: number] = [50, 91];
/** Turning by the golden angle, as a sunflower does, keeps heads out of rows. */
const GOLDEN = 137.508;

/** How far a bunch spreads from its middle, and how big each head is. */
function sizes(stems: number): { spread: number; head: number } {
  return {
    spread: stems === 1 ? 0 : Math.min(38.5, 9 * Math.pow(stems, 0.36)),
    head: Math.max(0.34, 1.12 * Math.pow(stems, -0.2)),
  };
}

/**
 * A shape with only the points that show at this size: a bunch is many small
 * heads, and each wreath leaf is drawn finely enough to stand alone.
 */
function thin(shape: Shape, apart: number): Shape {
  const d = shape.d.replace(/M[^MZ]+/g, (line) => {
    const points = line.slice(1).split("L");
    let [px, py] = [Infinity, Infinity];
    const kept = points.filter((point, i) => {
      const [x = 0, y = 0] = point.split(" ").map(Number);
      if (i < points.length - 1 && Math.hypot(x - px, y - py) < apart) return false;
      [px, py] = [x, y];
      return true;
    });
    return `M${kept.join("L")}`;
  });
  return { ...shape, d };
}

/** Neighbours in the same ink, as one path. */
function joined(shapes: Shape[]): Shape[] {
  const out: Shape[] = [];
  for (const shape of shapes) {
    const last = out[out.length - 1];
    if (last && last.fill === shape.fill && last.stroke === shape.stroke) last.d += shape.d;
    else out.push({ ...shape });
  }
  return out;
}

/** One head, its stem ending at `at`, leaning the way `at` points. */
function headOf(
  status: HealthStatus,
  at: Point,
  size: number,
  side: number,
  crowded: boolean,
  random: (index: number) => number,
): Shape[] {
  const [x, y, heading] = at;
  // Cut round each, so one head can be told from the next in a full bunch.
  const edge = crowded ? { stroke: PAPER, strokeWidth: 0.9 } : {};
  const veins = size > 0.75 ? 3 : 0;
  const cutOut = ([shape, ...rest]: Shape[]): Shape[] => [{ ...shape!, ...edge }, ...rest];
  if (status === "flourishing") {
    return flower(x, y, 12.5 * size, random(3) * 72);
  }
  if (status === "steady") {
    return cutOut(
      leaf([x, y, heading - 14 * side], 28 * side, 27 * size, 7.6 * size, INK.steady, veins),
    );
  }
  if (status === "needs_care") {
    // The stem bends over the side, and the leaf hangs from it.
    const stalk = spine(x - 7 * size * side, y, -90 + 14 * side, 92 * side, 13 * size);
    const [sx, sy, hang] = stalk[stalk.length - 1]!;
    return [
      { d: around(stalk, () => 0.75), fill: TWIG },
      ...cutOut(leaf([sx, sy, hang], 62 * side, 25 * size, 6.6 * size, INK.needs_care, veins)),
    ];
  }
  if (status === "strained") {
    return cutOut(
      leaf([x, y, heading - 14 * side], 290 * side, 43 * size, 4.4 * size, INK.strained, veins, true),
    );
  }
  return bud(at, 25 * size, random);
}

/** Each bunch once: it's asked for again whenever a filter changes. */
const drawn = new Map<string, Shape[]>();

/**
 * Everyone who stands the same way, gathered and tied: the wreaths' own
 * plants, a stem each. The plant says how things are and the size of the
 * bunch how many people. The same status and count give the same picture.
 *
 * Each status keeps its own outline as well as its own colour: flowers face
 * you, steady leaves stand up, amber ones hang over the sides, red ones curl
 * in on thin bare stems, and buds stay closed and pale.
 */
export function bunch(status: HealthStatus, people: number): Shape[] {
  const stems = stemsFor(people);
  const key = `${status} ${stems}`;
  const kept = drawn.get(key) ?? gather(status, stems);
  drawn.set(key, kept);
  return kept;
}

function gather(status: HealthStatus, stems: number): Shape[] {
  if (stems < 1 || status === "not_shown") return [];
  const random = seeded(status);
  const { spread, head } = sizes(stems);
  const [tx, ty] = TIE;
  const middle = ty - 26 * head - spread * 0.95 - 6;

  const heads = Array.from({ length: stems }, (_, i) => {
    // A few fan out side by side; more fill the bunch evenly.
    if (stems < 6) {
      const across = stems === 1 ? 0 : (2 * i) / (stems - 1) - 1;
      const [x, y] = step(tx, middle + spread, across * 44 - 90, spread * (i % 2 ? 1.55 : 1.15));
      return { i, x, y };
    }
    const [x, y] = step(0, 0, i * GOLDEN - 100, spread * Math.sqrt((i + 0.5) / stems));
    return { i, x: tx + x, y: middle + y * 0.86 };
  })
    // From the back of the bunch to the front.
    .sort((a, b) => a.y - b.y);

  let twigs = "";
  const tops: Shape[] = [];
  for (const { i, x, y } of heads) {
    const own = (k: number) => random(i * 11 + k);
    const side = Math.abs(x - tx) <= spread * 0.3 ? (i % 2 ? -1 : 1) : Math.sign(x - tx);
    // A hanging leaf's stem stops short of it, to bend over.
    const held = status === "needs_care" ? x - 7 * head * side : x;
    // Straight up out of the tie, then out to where the head is.
    const out = (Math.atan2(y - ty, held - tx) * 180) / Math.PI;
    const length = Math.hypot(held - tx, y - ty);
    const lean = (out + 90) * 0.35;
    const stem = spine(tx + (held - tx) * 0.05, ty, out - lean, lean * 2, length);
    const [ex, ey] = stem[stem.length - 1]!;
    twigs += around(stem, () => 0.75);
    if (stems > 1) {
      // And a little of it below.
      const foot = spine(tx + (held - tx) * 0.05, ty - 1, 180 + out - lean * 0.6, 0, 11 + own(5) * 4);
      twigs += around(foot, () => 0.75);
    }
    const top: Point = [
      status === "needs_care" ? x : ex,
      ey,
      out + lean + (own(2) - 0.5) * (stems > 1 ? 16 : 0),
    ];
    const size = head * (stems > 1 ? 0.93 + own(1) * 0.14 : 1);
    const fine = 0.3 + 0.9 * (1 - head);
    tops.push(...joined(headOf(status, top, size, side, stems > 2, own)).map((shape) => thin(shape, fine)));
  }
  const tie: Shape[] =
    stems > 1
      ? [
          {
            d: around([[tx - 4, ty, 0], [tx, ty + 0.6, 0], [tx + 4, ty, 0]], () => 1.7),
            fill: "#C9A96A",
            stroke: TWIG,
            strokeWidth: 0.5,
          },
        ]
      : [];
  return [thin({ d: twigs, fill: TWIG }, 2), ...tie, ...tops];
}
