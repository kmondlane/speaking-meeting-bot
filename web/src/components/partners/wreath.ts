import type { HealthStatus } from "@/lib/api/types";

/**
 * Draws a circle of people as a cut-paper wreath: one stretch of twig each,
 * grown with leaves that show how the two of you are doing. The shapes carry
 * the status as much as the colour does:
 *
 * - flourishing: the same open leaves, in flower
 * - steady: broad open leaves, in pairs
 * - needs care: amber leaves that hang from a bent stem, wherever they grow
 * - strained: thin red leaves, curled in, with bare twig between them
 * - too early to tell: closed, pale buds
 *
 * Everything is drawn in a 200 by 200 box.
 */

export interface Shape {
  d: string;
  fill: string;
  stroke?: string;
  strokeWidth?: number;
}

/** One leaf, bud or flower, with what the breeze needs to move it. */
export interface Part {
  /** Where it's held: a leaf's stalk on the twig, or a flower's middle. */
  at: [x: number, y: number];
  /** From there to its tip, in degrees. Null for a flower, seen from the front. */
  heading: number | null;
  shapes: Shape[];
  /** Its outlines in one path, for the paper's shadow. */
  shadow: string;
}

export interface Sprig {
  /** This person's stretch of twig, and what grows on it, from back to front. */
  twig: Shape;
  parts: Part[];
  /** The middle of this person's stretch, in degrees. */
  middle: number;
}

type Point = [x: number, y: number, heading: number];
type Random = (index: number) => number;

/** Each status's own paper. Home's graph is cut from the same. */
export const INK: Record<HealthStatus, string> = {
  flourishing: "#7A4480",
  steady: "#2C5640",
  needs_care: "#AD6D12",
  strained: "#9A3B2C",
  too_early: "#5F7F4E",
  not_shown: "#5F7F4E",
};
/** Veins are cut through to whatever the wreath lies on. */
const PAPER = "var(--wreath-paper, #E1E9DA)";
const TWIG = "#4B4A38";

const CENTRE = 100;
const RING = 72;
/** Bare twig between two people, in degrees. */
const GAP = 8;

const rad = (degrees: number) => (degrees * Math.PI) / 180;
const n1 = (value: number) => value.toFixed(1);

function step(x: number, y: number, heading: number, length: number): [number, number] {
  return [x + length * Math.cos(rad(heading)), y + length * Math.sin(rad(heading))];
}

/** A person's own numbers, from their id, so their leaves stay theirs. */
function seeded(seed: string): Random {
  let h = 2166137079;
  for (const c of seed) h = Math.imul(h ^ c.charCodeAt(0), 16777619);
  return (index) => {
    let x = Math.imul(h ^ (index * 2654435761), 1597334677);
    x ^= x >>> 15;
    x = Math.imul(x, 2246822519);
    x ^= x >>> 13;
    return (x >>> 0) / 4294967296;
  };
}

/** A place around the circle, in percent of the box. */
export function spot(degrees: number, radius: number): { left: string; top: string } {
  const [x, y] = step(CENTRE, CENTRE, degrees, radius);
  return { left: `${n1(x / 2)}%`, top: `${n1(y / 2)}%` };
}

/**
 * A curve that starts at a point and turns by `bend` degrees on its way.
 * `late` is how much of the turn waits for the far end: 1 starts straight.
 */
function spine(
  x: number,
  y: number,
  heading: number,
  bend: number,
  length: number,
  late = 0.4,
): Point[] {
  const steps = Math.max(14, Math.ceil(Math.abs(bend) / 8));
  const out: Point[] = [[x, y, heading]];
  for (let i = 1; i <= steps; i++) {
    const t = i / steps;
    const turned = heading + bend * t * (t * late + 1 - late);
    const [px, py] = out[i - 1]!;
    const [qx, qy] = step(px, py, turned, length / steps);
    out.push([qx, qy, turned]);
  }
  return out;
}

/** The outline around a curve, `half(t)` wide on each side of it. */
function around(middle: Point[], half: (t: number) => number): string {
  const last = middle.length - 1;
  const side = (sign: number) =>
    middle.map(([x, y, g], i) => step(x, y, g + 90 * sign, half(i / last)));
  return (
    [...side(-1), ...side(1).reverse()]
      .map(([x, y], i) => `${i ? "L" : "M"}${n1(x)} ${n1(y)}`)
      .join("") + "Z"
  );
}

/**
 * A solid leaf with its midrib, and its veins when it's big enough, cut out.
 * A curled one shows the veins on the outside of the curl only.
 */
function leaf(
  [x, y, heading]: Point,
  bend: number,
  length: number,
  width: number,
  ink: string,
  veins: number,
  curled = false,
): Shape[] {
  const middle = spine(x, y, heading, bend, length, curled ? 0.75 : 0.4);
  const last = middle.length - 1;
  const half = (t: number) =>
    width * Math.pow(Math.sin(Math.PI * Math.pow(t, 0.78)), 0.88) * (1 - 0.12 * t);
  const out: Shape[] = [{ d: around(middle, half), fill: ink }];

  const cut = width * (curled ? 0.17 : 0.1);
  let cuts = "";
  for (let j = 0; j < veins; j++) {
    for (const sign of curled ? [-1] : [-1, 1]) {
      const from = 0.12 + (0.62 * (j + (sign > 0 ? 0.35 : 0))) / veins;
      const [ax, ay, ag] = middle[Math.round(from * last)]!;
      const to = Math.min(1, from + 0.16);
      const [bx, by, bg] = middle[Math.round(to * last)]!;
      const [ex, ey] = step(bx, by, bg + 90 * sign, half(to) * 0.82);
      const [px, py] = step(ax, ay, ag, cut);
      const [qx, qy] = step(ax, ay, ag, -cut);
      cuts += `M${n1(px)} ${n1(py)}L${n1(ex)} ${n1(ey)}L${n1(qx)} ${n1(qy)}Z`;
    }
  }
  const rib = Math.max(0.5, width * 0.1);
  cuts += around(middle.slice(0, last), (t) => rib * (1 - 0.8 * t));
  out.push({ d: cuts, fill: PAPER });
  return out;
}

/** A closed bud: pale petals held by two green sepals. */
function bud(
  [x, y, heading]: Point,
  length: number,
  random: Random,
  lined = false,
): Shape[] {
  const petal = (off: number, reach: number, width: number) =>
    around(spine(x, y, heading + off, -off * 1.2, length * reach), (t) =>
      length * width * Math.pow(Math.sin(Math.PI * Math.pow(t, 0.62)), 0.9),
    );
  const fat = 0.2 + random(8) * 0.04;
  const line = { stroke: INK.too_early, strokeWidth: 0.8 };
  const crease = (off: number, reach: number): Shape => ({
    d: spine(x, y, heading + off, -off * 1.2, length * reach)
      .slice(5)
      .map(([px, py], i) => `${i ? "L" : "M"}${n1(px)} ${n1(py)}`)
      .join(""),
    fill: "none",
    stroke: INK.too_early,
    strokeWidth: 0.5,
  });
  return [
    { d: petal(-13, 0.94, fat), fill: "#FBF8EE", ...line },
    { d: petal(13, 0.92, fat), fill: "#FBF8EE", ...line },
    { d: petal(0, 1, fat), fill: "#FFFDF6", ...line },
    ...(lined ? [crease(-6, 0.86), crease(0, 0.92), crease(6, 0.82)] : []),
    { d: petal(-20, 0.56 + random(7) * 0.1, 0.15), fill: "#4E6E40" },
    { d: petal(20, 0.5 + random(6) * 0.1, 0.15), fill: "#6C8C58" },
  ];
}

/** An open flower, seen from the front: five petals around a gold centre. */
export function flower(x: number, y: number, radius: number, turn: number): Shape[] {
  const out: Shape[] = [];
  let creases = "";
  for (let i = 0; i < 5; i++) {
    const heading = turn + i * 72;
    const [bx, by] = step(x, y, heading, radius * 0.12);
    out.push({
      // Widest near the tip, so the petals open out and meet at their sides.
      d: around(
        spine(bx, by, heading, 8, radius * 0.9),
        (t) => radius * 0.37 * Math.pow(Math.sin(Math.PI * Math.pow(t, 1.5)), 0.62),
      ),
      fill: INK.flourishing,
      stroke: PAPER,
      strokeWidth: radius * 0.045,
    });
    for (const off of [-13, 0, 13]) {
      const [cx, cy] = step(x, y, heading + off, radius * 0.3);
      creases += around(
        spine(cx, cy, heading + off, off * 0.5, radius * (off ? 0.32 : 0.46)),
        (t) => radius * 0.03 * (1 - 0.8 * t),
      );
    }
  }
  out.push({ d: creases, fill: PAPER });
  const disc = (r: number) => around(spine(x - r, y, 0, 0, r * 2), (t) => r * 2 * Math.sqrt(t * (1 - t)));
  out.push({ d: disc(radius * 0.25), fill: "#E0A93B", stroke: PAPER, strokeWidth: radius * 0.045 });
  out.push({ d: disc(radius * 0.1), fill: "#8A5A12" });
  return out;
}

/** How far apart leaves sit along the twig, by status. */
const SPACING: Record<HealthStatus, number> = {
  flourishing: 23,
  steady: 21,
  needs_care: 31,
  strained: 36,
  too_early: 29,
  not_shown: 29,
};

function part([x, y]: [number, number], shapes: Shape[], flat = false): Part {
  const shadow = shapes
    .filter((s) => s.fill !== PAPER && s.fill !== "none")
    .map((s) => s.d)
    .join("");
  // The tip is whatever is furthest from where it's held.
  const numbers = (shadow.match(/-?[\d.]+/g) ?? []).map(Number);
  let far = 0;
  let heading = 0;
  for (let i = 0; i + 1 < numbers.length; i += 2) {
    const dx = numbers[i]! - x;
    const dy = numbers[i + 1]! - y;
    if (Math.hypot(dx, dy) <= far) continue;
    far = Math.hypot(dx, dy);
    heading = Math.round((Math.atan2(dy, dx) * 180) / Math.PI);
  }
  return { at: [x, y], heading: flat ? null : heading, shapes, shadow };
}

function grow(
  status: HealthStatus,
  at: (degrees: number) => Point,
  from: number,
  to: number,
  veins: number,
  random: Random,
  parted: boolean,
): Part[] {
  // No status is given: the twig stays bare.
  if (status === "not_shown") return [];
  const arc = rad(to - from) * RING;
  let count = Math.max(1, Math.round(arc / SPACING[status]));
  // Flowers take turns with leaves, and one comes last, so the stretch never
  // ends looking like a steady one.
  if (status === "flourishing" && count % 2 === 0) count -= 1;
  // Crowded circles get smaller leaves, so each person keeps their own. The
  // ones that hang need the most room to stay on their own stretch.
  const size = Math.min(1, Math.max(0.45, arc / (status === "needs_care" ? 40 : 24)));
  const out: Part[] = [];
  // Flowers lie on top of the leaves.
  const blooms: Part[] = [];
  for (let i = 0; i < count; i++) {
    const wobble = (k: number) => random(i * 7 + k) * 2 - 1;
    const pace = (to - from) / count;
    // A hanging leaf starts from the higher end of its stretch: on the left
    // of the circle that's the far one.
    const falling = status === "needs_care" && Math.cos(rad(from + pace * (i + 0.5))) < 0;
    const place = from + pace * (i + (falling ? 0.76 : 0.24) + wobble(3) * 0.05);
    // Leaves lean forward, so more room is left before the middle than after.
    const fromMiddle = place - (from + to) / 2;
    const blooming = status === "flourishing" && i % 2 === 0;
    if (parted && fromMiddle > (blooming ? -20 : -30) && fromMiddle < (blooming ? 20 : 13)) continue;
    const [x, y, along] = at(place);
    const scale = size * (1 + wobble(1) * 0.13);
    if (blooming) {
      const [fx, fy] = step(x, y, along - 78 + wobble(2) * 10, 11 * scale);
      blooms.push(part([fx, fy], flower(fx, fy, 15 * scale, wobble(4) * 36), true));
    } else if (status === "steady" || status === "flourishing") {
      const [ix, iy, inward] = at(place + pace * 0.42);
      out.push(
        part([ix, iy], leaf([ix, iy, inward + 22], -34, 15 * scale, 4 * scale, INK.steady, 0)),
        part(
          [x, y],
          leaf([x, y, along - 46 + wobble(2) * 10], 30, 33 * scale, 8.4 * scale, INK.steady, veins),
        ),
      );
    } else if (status === "needs_care") {
      // Out from the twig, then over and down towards the foot of the page.
      const out0 = along - 90 + wobble(2) * 8;
      const fall = ((((90 - out0) % 360) + 540) % 360) - 180;
      const stalk = spine(x, y, out0, fall * 0.62, 17 * scale);
      const [sx, sy, hang] = stalk[stalk.length - 1]!;
      out.push(
        part(
          [x, y],
          [
            { d: around(stalk, () => 0.9 * size), fill: TWIG },
            ...leaf([sx, sy, hang], fall * 0.38, 28 * scale, 7.4 * scale, INK.needs_care, veins),
          ],
        ),
      );
    } else if (status === "strained") {
      const stalk = spine(x, y, along - 82 + wobble(2) * 12, 16, 8 * scale);
      const [sx, sy, curl] = stalk[stalk.length - 1]!;
      out.push(
        part(
          [x, y],
          [
            { d: around(stalk, () => 0.8 * size), fill: TWIG },
            ...leaf([sx, sy, curl - 6], 250, 44 * scale, 5.6 * scale, INK.strained, veins, true),
          ],
        ),
      );
    } else {
      const stalk = spine(x, y, along - 34 + wobble(2) * 12, -22, 7 * scale);
      out.push(
        part(
          [x, y],
          [
            { d: around(stalk, () => 0.9 * size), fill: TWIG },
            ...bud(stalk[stalk.length - 1]!, 22 * scale, random, veins > 5),
          ],
        ),
      );
    }
  }
  return [...out, ...blooms];
}

/**
 * One sprig per person, clockwise from the top. `veins` is how many pairs to
 * cut in each big leaf. With `parted`, the leaves make way in the middle of
 * each stretch, for an initial to sit there.
 */
export function wreath(
  people: { id: string; status: HealthStatus }[],
  veins: number,
  parted = false,
): Sprig[] {
  const share = 360 / people.length;
  const gap = Math.min(GAP, share * 0.25);
  return people.map((person, index) => {
    const random = seeded(person.id);
    const from = -90 + share * index + gap / 2;
    const to = -90 + share * (index + 1) - gap / 2;
    const at = (degrees: number): Point => {
      const [x, y] = step(CENTRE, CENTRE, degrees, RING + Math.sin(rad(degrees * 5)) * 0.8);
      return [x, y, degrees + 90];
    };
    const bends = Math.max(4, Math.ceil((to - from) / 6));
    const twig = around(
      Array.from({ length: bends + 1 }, (_, i) => at(from + ((to - from) * i) / bends)),
      (t) => 1.5 - 0.7 * t,
    );
    return {
      twig: { d: twig, fill: TWIG },
      parts: grow(person.status, at, from, to, veins, random, parted),
      middle: (from + to) / 2,
    };
  });
}

/** One leaf or bud on its own, for the status filter. Drawn in a 40 by 40 box. */
export function statusMark(status: HealthStatus): Shape[] {
  const still: Random = () => 0.5;
  if (status === "not_shown") return [];
  if (status === "flourishing") {
    return [
      { d: around(spine(15, 38, -82, 12, 15), () => 0.9), fill: TWIG },
      ...leaf([15.5, 35, -18], -24, 15, 4, INK.steady, 0),
      ...flower(20, 15, 13.5, -90),
    ];
  }
  if (status === "steady") {
    return [
      { d: around(spine(13, 37, -82, 10, 8), () => 0.9), fill: TWIG },
      ...leaf([14, 30, -72], 28, 29, 8.2, INK.steady, 4),
    ];
  }
  if (status === "needs_care") {
    const stem = spine(7, 37, -86, 62, 23);
    return [
      { d: around(stem, () => 0.9), fill: TWIG },
      ...leaf([...stem[stem.length - 1]!.slice(0, 2), -2] as unknown as Point, 72, 25, 6.4, INK.needs_care, 4),
    ];
  }
  if (status === "strained") {
    const stem = spine(17, 37, -100, 16, 12);
    return [
      { d: around(stem, () => 0.9), fill: TWIG },
      ...leaf([...stem[stem.length - 1]!.slice(0, 2), -100] as unknown as Point, 258, 41, 5.2, INK.strained, 5, true),
    ];
  }
  return [
    { d: around(spine(19, 37, -84, 6, 8), () => 0.9), fill: TWIG },
    ...bud([20, 29, -82], 25, still, true),
  ];
}
