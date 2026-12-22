import * as React from "react";

/**
 * Lets a hand pass through cut-paper leaves: Home's graph and the wreaths on
 * People. The cursor or a finger moves the air along its way. The air parts
 * around it, goes along with it, and closes again behind it. Each leaf is held
 * at its stalk and gives way by itself: the stalk turns a little, the blade
 * curves, and the tip, which is slower, comes after. Bigger leaves are slower
 * than small ones, and no two are quite alike, so they never move as one.
 *
 * Every status answers by the same rule. No leaf changes colour or size, a
 * bend stops well short of another status's shape, and each leaf goes back to
 * exactly the outline it was drawn with, so the motion says nothing about how
 * things are. Only what the air reaches is drawn again.
 *
 * It all stops by itself a few seconds after the last touch, and off screen.
 * Nothing moves for people who ask for less motion.
 *
 * What it looks for inside `root` (drawn with leaves/paper.tsx):
 * - [data-leaf="x y"]: a leaf's paths, and where its stalk is held
 * - [data-bloom="x y"]: a flower's middle, with [data-petal="degrees"] in it
 * - [data-shade]: their shadows, in the same order within a [data-sprig]
 * - [data-ring="x y radius"]: a wreath, whose leaves also go round with a stir
 */

/** How it feels to go through the leaves. */
interface Feel {
  /** How wide the hand's air is, in leaves. */
  reach: number;
  /** How long the air it moved keeps going, in seconds, and how fast. */
  life: number;
  drift: number;
  /** How much leaves part to the sides, rather than go along. */
  part: number;
  /** Circles that travel out from the hand, as on water: how strong. */
  circles: number;
  /** How quickly a middling leaf springs back, and how soon it's still. */
  spring: number;
  drag: number;
  /** How far the stalk turns and the blade curves at most, in degrees. */
  turn: number;
  curl: number;
}

/** How Diadi's leaves move. */
const THROUGH: Feel = {
  reach: 0.9,
  life: 0.2,
  drift: 60,
  part: 0.95,
  circles: 0,
  spring: 7,
  drag: 0.25,
  turn: 16,
  curl: 36,
};
/**
 * Two others, only to compare it with: e2e/sample_home.mjs sets data-leaves
 * on the page. Nothing in Diadi does.
 */
const FEELS: Record<string, Feel> = {
  through: THROUGH,
  wind: {
    reach: 2.5,
    life: 0.85,
    drift: 230,
    part: 0.1,
    circles: 0,
    spring: 4.8,
    drag: 0.34,
    turn: 14,
    curl: 32,
  },
  pond: {
    reach: 0.6,
    life: 0.12,
    drift: 0,
    part: 0.5,
    circles: 1.5,
    spring: 8.5,
    drag: 0.3,
    turn: 14,
    curl: 30,
  },
};

const STEP = 1 / 120;
/** As much air as one hand can leave behind. */
const MOST_PUFFS = 48;
/** How fast circles travel, in pixels a second. */
const CIRCLE_SPEED = 300;
/** Leaves near a hand that has just moved go on swaying this long. */
const SWAY_MS = 1200;
const SWAY = 0.09;
const GREETING_SECONDS = 1.5;
/** Below this nobody can see it: the leaf is back. */
const STILL = 0.01;
/**
 * A change this small, in degrees, isn't worth drawing: under half a pixel.
 * On a computer that can't keep up it's a little more, to help it to.
 */
const UNSEEN = 0.4;

const rad = (degrees: number) => (degrees * Math.PI) / 180;

type Point = [x: number, y: number];

/** A path that bends: its points from the stalk, and how far along each is. */
interface Blade {
  element: SVGPathElement;
  /** What React drew, and what was last written over it. */
  drawn: string;
  wrote: string | null;
  /** The commands, with the number of points after each. */
  commands: [letter: string, points: number][];
  dx: number[];
  dy: number[];
  /** 0 at the stalk, 1 at the tip. */
  along: number[];
}

/** Where the air has a leaf's stalk (s) and, later, its tip (t); and how fast they go. */
interface Swing {
  sx: number;
  sy: number;
  svx: number;
  svy: number;
  tx: number;
  ty: number;
  tvx: number;
  tvy: number;
}
const AT_REST: Swing = { sx: 0, sy: 0, svx: 0, svy: 0, tx: 0, ty: 0, tvx: 0, tvy: 0 };

interface Leaf {
  element: SVGGElement;
  held: Point;
  /** Null for a flower. */
  blades: Blade[] | null;
  petals: { element: SVGGElement; heading: number }[];
  shade: { element: SVGGraphicsElement; at: string | null } | null;
  ring: Ring | null;
  /** From the stalk to the tip, as drawn. */
  toTip: Point;
  /** On the screen, from the root's corner: its middle, heading and length. */
  x: number;
  y: number;
  cos: number;
  sin: number;
  length: number;
  scale: number;
  shown: boolean;
  /** Its own: how stiff, which way it gives when pushed end on, when it sways. */
  stiff: number;
  lean: number;
  phase: number;
  swing: Swing;
  moved: boolean;
  /** Where its stalk and tip were when it was last drawn. */
  shownAt: Swing | null;
}

interface Ring {
  element: SVGSVGElement;
  x: number;
  y: number;
  radius: number;
  /** How hard it's being stirred, and which way round. */
  spin: number;
}

/** Air a hand moved: where, which way, how hard and how long ago. */
interface Puff {
  x: number;
  y: number;
  dx: number;
  dy: number;
  force: number;
  age: number;
  /** A circle on the water, not a push. */
  circle: boolean;
}

function numbers(text: string | undefined): number[] {
  return (text ?? "").split(" ").map(Number);
}

/** A leaf's own number from 0 to 1, always the same. */
function own(index: number, k: number): number {
  const n = Math.sin((index + 1) * 12.9898 + k * 78.233) * 43758.5453;
  return n - Math.floor(n);
}

function bladeOf(element: SVGPathElement, [heldX, heldY]: Point): Blade {
  const drawn = element.getAttribute("d") ?? "";
  const commands: Blade["commands"] = [];
  const dx: number[] = [];
  const dy: number[] = [];
  for (const command of drawn.match(/[MLCQZ][^MLCQZ]*/g) ?? []) {
    const values = (command.match(/-?[\d.]+/g) ?? []).map(Number);
    commands.push([command.charAt(0), values.length / 2]);
    for (let i = 0; i < values.length; i += 2) {
      dx.push(values[i]! - heldX);
      dy.push(values[i + 1]! - heldY);
    }
  }
  const along = dx.map((x, i) => Math.hypot(x, dy[i]!));
  return { element, drawn, wrote: null, commands, dx, dy, along };
}

/**
 * A coordinate as text, to a twentieth. Turning numbers into text was most of
 * the work of a frame, and the same few thousand come round again and again.
 */
const written = new Map<number, string>();
function text(value: number): string {
  const twentieths = Math.round(value * 20);
  let made = written.get(twentieths);
  if (made === undefined) {
    made = `${twentieths / 20} `;
    written.set(twentieths, made);
  }
  return made;
}

/** The path with its stalk turned and its blade curved. It gets no longer. */
function bend({ commands, dx, dy, along }: Blade, held: Point, turn: number, curl: number): string {
  let out = "";
  let i = 0;
  for (const [letter, points] of commands) {
    out += letter;
    for (const end = i + points; i < end; i++) {
      const angle = turn + curl * along[i]!;
      const cos = Math.cos(angle);
      const sin = Math.sin(angle);
      out += text(held[0] + cos * dx[i]! - sin * dy[i]!);
      out += text(held[1] + sin * dx[i]! + cos * dy[i]!);
    }
  }
  return out;
}

class Breeze {
  private leaves: Leaf[] = [];
  private rings: Ring[] = [];
  private puffs: Puff[] = [];
  /** The room a middling leaf takes, in pixels. */
  private unit = 40;
  private width = 0;

  /** Where the pointer last was on the screen, until a frame has looked. */
  private pointer: { x: number; y: number; at: number } | null = null;
  private hand: { x: number; y: number; at: number } | null = null;
  private from: { x: number; y: number; at: number } | null = null;
  private lastHand = { x: 0, y: 0, at: -Infinity };
  /** How far it went since it last left air behind, and since a circle. */
  private gone = 0;
  private circled = Infinity;
  private speed = 0;
  private greeting: number | null = null;
  private greeted = false;

  private feel = THROUGH;
  private frame = 0;
  private last = 0;
  private owed = 0;
  private seconds = 0;
  private visible = false;
  private readonly less = window.matchMedia("(prefers-reduced-motion: reduce)");
  private readonly undo: (() => void)[] = [];

  constructor(
    private readonly root: HTMLElement,
    surface: HTMLElement,
  ) {
    const listen = <K extends keyof HTMLElementEventMap>(
      type: K,
      handler: (event: HTMLElementEventMap[K]) => void,
    ) => {
      surface.addEventListener(type, handler, { passive: true });
      this.undo.push(() => surface.removeEventListener(type, handler));
    };
    listen("pointermove", (event) => {
      if (event.pointerType !== "touch") this.move(event.clientX, event.clientY);
    });
    listen("pointerleave", () => this.lift());
    // A finger is followed by its touches, which only watch: the page scrolls
    // up and down as it always does, and nothing here can hold it back. Going
    // sideways is ours (touch-action on the leaves), or it would go back a page.
    listen("touchstart", () => this.lift());
    listen("touchmove", (event) => {
      const touch = event.touches.length === 1 ? event.touches[0] : undefined;
      if (touch) this.move(touch.clientX, touch.clientY);
      else this.lift();
    });
    listen("touchend", () => this.lift());
    listen("touchcancel", () => this.lift());

    const seen = new IntersectionObserver(
      ([entry]) => {
        this.visible = Boolean(entry?.isIntersecting);
        if (!this.visible) return this.rest();
        // One breath of wind the first time it's in view, to say it can move.
        if (!this.greeted && entry!.intersectionRatio >= 0.5 && !this.less.matches) {
          this.greeted = true;
          this.greeting = 0;
          this.wake();
        }
      },
      { threshold: [0, 0.5] },
    );
    seen.observe(root);
    const resized = new ResizeObserver(() => this.measure());
    resized.observe(root);
    const changed = () => this.rest();
    this.less.addEventListener("change", changed);
    this.undo.push(
      () => seen.disconnect(),
      () => resized.disconnect(),
      () => this.less.removeEventListener("change", changed),
      () => this.rest(),
    );
  }

  /**
   * React drew the leaves, or drew them again. One that was moving goes on
   * from where it was, with its new outline if it has one.
   */
  read(): void {
    const before = new Map(this.leaves.map((leaf) => [leaf.element, leaf.swing]));
    const spins = new Map(this.rings.map((ring) => [ring.element, ring.spin]));
    for (const leaf of this.leaves) this.settle(leaf);
    const rings = new Map<Element, Ring>();
    this.root.querySelectorAll<SVGSVGElement>("[data-ring]").forEach((element) => {
      rings.set(element, { element, x: 0, y: 0, radius: 0, spin: spins.get(element) ?? 0 });
    });
    this.rings = Array.from(rings.values());
    this.leaves = [];
    this.root.querySelectorAll<SVGGElement>("[data-sprig]").forEach((sprig) => {
      const shades = sprig.querySelectorAll<SVGGraphicsElement>("[data-shade]");
      const wreath = sprig.closest("[data-ring]");
      const ring = (wreath && rings.get(wreath)) ?? null;
      sprig.querySelectorAll<SVGGElement>("[data-leaf], [data-bloom]").forEach((element, i) => {
        this.leaves.push(this.leafOf(element, shades[i], ring, before.get(element)));
      });
    });
    this.measure();
    if (!this.frame) return;
    // In the same frame, so a leaf on the move is never seen at rest.
    for (const leaf of this.leaves) {
      if (leaf.shown && leaf.swing.sx + leaf.swing.tx !== 0) this.draw(leaf);
    }
  }

  private leafOf(
    element: SVGGElement,
    shade: SVGGraphicsElement | undefined,
    ring: Ring | null,
    swing: Swing | undefined,
  ): Leaf {
    const { leaf, bloom } = element.dataset;
    const [heldX = 0, heldY = 0] = numbers(leaf ?? bloom);
    const held: Point = [heldX, heldY];
    const blades =
      leaf === undefined
        ? null
        : Array.from(element.querySelectorAll("path"), (path) => bladeOf(path, held));
    if (blades && shade instanceof SVGPathElement) blades.push(bladeOf(shade, held));
    // The tip is whatever is furthest from the stalk.
    let long = 0;
    let toTip: Point = [0, 0];
    for (const { along, dx, dy } of blades ?? []) {
      along.forEach((far, i) => {
        if (far > long) [long, toTip] = [far, [dx[i]!, dy[i]!]];
      });
    }
    for (const blade of blades ?? []) blade.along = blade.along.map((far) => far / long);
    const index = this.leaves.length;
    return {
      element,
      held,
      blades,
      petals: Array.from(element.querySelectorAll<SVGGElement>("[data-petal]"), (petal) => ({
        element: petal,
        heading: rad(Number(petal.dataset.petal)),
      })),
      shade: shade ? { element: shade, at: shade.getAttribute("transform") } : null,
      ring,
      toTip,
      x: 0,
      y: 0,
      cos: 1,
      sin: 0,
      length: 1,
      scale: 1,
      shown: false,
      stiff: 0.86 + 0.28 * own(index, 1),
      lean: own(index, 2) < 0.5 ? -1 : 1,
      phase: own(index, 3) * 6.3,
      swing: swing ?? { ...AT_REST },
      moved: false,
      shownAt: null,
    };
  }

  /** A small push at one place, the way the arrow keys went. */
  puff(at: Element, dx: number, dy: number): void {
    if (this.less.matches || !this.visible) return;
    const box = at.getBoundingClientRect();
    const root = this.root.getBoundingClientRect();
    const x = box.left + box.width / 2 - root.left;
    const y = box.top + box.height / 2 - root.top;
    this.wake();
    this.puffs.push({ x, y, dx, dy, force: 1, age: 0, circle: false });
    if (this.feel.circles) this.puffs.push({ x, y, dx, dy, force: 0.7, age: 0, circle: true });
  }

  /** A wreath reached with the keyboard goes round a little. */
  stir(at: Element): void {
    if (this.less.matches || !this.visible) return;
    this.wake();
    for (const ring of this.rings) if (at.contains(ring.element)) ring.spin = 0.8;
  }

  stop(): void {
    this.undo.forEach((undo) => undo());
  }

  /** Where everything is, from the root's corner: scrolling doesn't change it. */
  private measure(): void {
    const root = this.root.getBoundingClientRect();
    this.width = root.width;
    for (const ring of this.rings) {
      const [x = 0, y = 0, radius = 0] = numbers(ring.element.dataset.ring);
      const m = ring.element.getScreenCTM();
      if (!m) continue;
      ring.x = m.a * x + m.c * y + m.e - root.left;
      ring.y = m.b * x + m.d * y + m.f - root.top;
      ring.radius = radius * m.a;
    }
    const lengths: number[] = [];
    for (const leaf of this.leaves) {
      const around = leaf.element.parentNode as SVGGraphicsElement;
      const m = around.getScreenCTM();
      // A wreath only shown at another width has no box here.
      leaf.shown = m !== null && around.getClientRects().length > 0;
      if (!m || !leaf.shown) continue;
      const [tipX, tipY] = leaf.toTip;
      const x = leaf.held[0] + tipX * 0.55;
      const y = leaf.held[1] + tipY * 0.55;
      leaf.x = m.a * x + m.c * y + m.e - root.left;
      leaf.y = m.b * x + m.d * y + m.f - root.top;
      leaf.scale = Math.hypot(m.a, m.b);
      if (leaf.blades) {
        const across = m.a * tipX + m.c * tipY;
        const down = m.b * tipX + m.d * tipY;
        leaf.length = Math.hypot(across, down) || 1;
        leaf.cos = across / leaf.length;
        leaf.sin = down / leaf.length;
        lengths.push(leaf.length);
      } else {
        // A flower's petals turn in its own drawing, which may lie at an angle.
        leaf.cos = m.a / leaf.scale;
        leaf.sin = m.b / leaf.scale;
      }
    }
    lengths.sort((a, b) => a - b);
    const middling = lengths[lengths.length >> 1] ?? 34;
    this.unit = Math.min(72, Math.max(30, middling * 1.15));
  }

  private move(clientX: number, clientY: number): void {
    if (this.less.matches || !this.visible) return;
    this.pointer = { x: clientX, y: clientY, at: performance.now() };
    this.wake();
  }

  /** Where the pointer is among the leaves: looked up once a frame, before drawing. */
  private place(): void {
    if (!this.pointer) return;
    const box = this.root.getBoundingClientRect();
    const { x, y, at } = this.pointer;
    this.pointer = null;
    this.hand = { x: x - box.left, y: y - box.top, at };
    // Where it came in is where it starts: no push for getting here.
    this.from ??= this.hand;
    this.lastHand = this.hand;
  }

  private lift(): void {
    this.pointer = null;
    this.hand = null;
    this.from = null;
    this.speed = 0;
    this.gone = 0;
    this.circled = Infinity;
  }

  private wake(): void {
    if (this.frame || !this.visible) return;
    this.feel = FEELS[document.documentElement.dataset.leaves ?? ""] ?? THROUGH;
    this.measure();
    this.last = performance.now();
    this.owed = 0;
    this.frame = requestAnimationFrame(this.tick);
  }

  /** Every leaf back where it belongs, and nothing running. */
  private rest(): void {
    cancelAnimationFrame(this.frame);
    this.frame = 0;
    this.greeting = null;
    this.puffs = [];
    this.lift();
    this.lastHand.at = -Infinity;
    for (const ring of this.rings) ring.spin = 0;
    for (const leaf of this.leaves) this.stopLeaf(leaf);
  }

  private stopLeaf(leaf: Leaf): void {
    leaf.swing = { ...AT_REST };
    this.settle(leaf);
  }

  private readonly tick = (now: number): void => {
    // Coming back to the tab, or after a slow frame, it doesn't catch up.
    const passed = Math.min(Math.max(now - this.last, 0) / 1000, 0.05);
    this.last = now;
    this.seconds += passed;
    this.place();
    this.follow();
    const { life, drift } = this.feel;
    for (const puff of this.puffs) {
      puff.age += passed;
      if (puff.circle) continue;
      const way = Math.exp(-puff.age / life) * drift * passed;
      puff.x += puff.dx * way;
      puff.y += puff.dy * way;
    }
    this.puffs = this.puffs.filter((puff) => puff.age < (puff.circle ? 1.8 : life * 4));
    for (const ring of this.rings) ring.spin *= Math.exp(-passed / 0.55);
    if (this.greeting !== null) {
      this.greeting += passed / GREETING_SECONDS;
      if (this.greeting >= 1) this.greeting = null;
    }

    this.owed += passed;
    const steps = Math.floor(this.owed / STEP);
    this.owed -= steps * STEP;
    const sinceHand = now - this.lastHand.at;
    let busy = this.greeting !== null || this.puffs.length > 0 || sinceHand < SWAY_MS;
    for (const leaf of this.leaves) {
      if (!leaf.shown) continue;
      const [ax, ay] = this.air(leaf, sinceHand);
      const calm = Math.abs(ax) + Math.abs(ay) < STILL;
      if (calm && !leaf.moved) continue;
      this.give(leaf, ax, ay, steps);
      const { sx, sy, svx, svy, tx, ty, tvx, tvy } = leaf.swing;
      const most = Math.max(
        Math.hypot(sx, sy),
        Math.hypot(tx, ty),
        Math.hypot(svx, svy) / 8,
        Math.hypot(tvx, tvy) / 8,
      );
      if (calm && most < STILL) {
        this.stopLeaf(leaf);
        continue;
      }
      busy = true;
      if (this.seen(leaf, passed > 0.028 ? UNSEEN * 3 : UNSEEN)) this.draw(leaf);
    }
    if (!busy) return this.rest();
    this.frame = requestAnimationFrame(this.tick);
  };

  /** Leaves air behind all along the hand's way since the last frame. */
  private follow(): void {
    const { hand, from, feel, unit } = this;
    if (!hand || !from) return;
    this.from = hand;
    const dx = hand.x - from.x;
    const dy = hand.y - from.y;
    const far = Math.hypot(dx, dy);
    if (far < 0.05) {
      this.speed *= 0.8;
      return;
    }
    // In leaves a second: as brisk among a phone's small leaves as big ones.
    const took = Math.max(8, hand.at - from.at);
    this.speed += ((far / unit / took) * 1000 - this.speed) * 0.45;
    const force = Math.min(1, this.speed / 13) ** 0.75;
    const apart = unit * feel.reach * 0.55;
    for (let way = apart - this.gone; way <= far; way += apart) {
      const t = way / far;
      this.puffs.push({
        x: from.x + dx * t,
        y: from.y + dy * t,
        dx: dx / far,
        dy: dy / far,
        force,
        // What it passed first has had longer to come back.
        age: ((1 - t) * Math.min(50, took)) / 1000,
        circle: false,
      });
    }
    this.gone = (this.gone + far) % apart;
    this.circled += far;
    if (feel.circles && this.circled > unit * 1.9) {
      this.circled = 0;
      this.puffs.push({ x: hand.x, y: hand.y, dx: 0, dy: 0, force, age: 0, circle: true });
    }
    if (this.puffs.length > MOST_PUFFS) this.puffs.splice(0, this.puffs.length - MOST_PUFFS);
    // Going past one side of a wreath turns it that way; straight through the
    // middle doesn't.
    for (const ring of this.rings) {
      const outX = hand.x - ring.x;
      const outY = hand.y - ring.y;
      if (!ring.radius || Math.hypot(outX, outY) > ring.radius * 1.3) continue;
      const stirred = (outX * dy - outY * dx) / (ring.radius * ring.radius);
      ring.spin = Math.max(-1, Math.min(1, ring.spin + stirred * 1.1));
    }
  }

  /** The air at a leaf: which way, and how hard, 1 being all a leaf can feel. */
  private air(leaf: Leaf, sinceHand: number): Point {
    const { feel, unit } = this;
    let ax = 0;
    let ay = 0;
    for (const { x, y, dx, dy, force, age, circle } of this.puffs) {
      const outX = leaf.x - x;
      const outY = leaf.y - y;
      const off = Math.hypot(outX, outY);
      if (circle) {
        const near = (off - CIRCLE_SPEED * age) / (unit * 0.75);
        if (Math.abs(near) > 3 || off < 1) continue;
        // Out with the crest, and in with the troughs around it.
        const crest = (1 - near * near * 0.9) * Math.exp(-near * near * 0.7);
        const push = (feel.circles * force * crest * Math.exp(-age / 0.75)) / off;
        ax += push * outX;
        ay += push * outY;
        continue;
      }
      const reach = unit * feel.reach * (1 + age * 0.8);
      if (off > reach * 2.6) continue;
      const push = 0.85 * force * Math.exp(-(off * off) / (2 * reach * reach) - age / feel.life);
      // Out of the hand's way first, then in again behind it.
      const aside =
        off > 1
          ? (1.6 * feel.part * (1 - age / feel.life / 1.3) * Math.min(1, off / reach)) / off
          : 0;
      ax += push * (dx + aside * outX);
      ay += push * (dy + aside * outY);
    }
    if (leaf.ring && Math.abs(leaf.ring.spin) > 0.01) {
      const { x, y, radius, spin } = leaf.ring;
      ax -= (spin * 0.8 * (leaf.y - y)) / radius;
      ay += (spin * 0.8 * (leaf.x - x)) / radius;
    }
    if (this.greeting !== null) {
      const front = (-0.25 + 1.5 * this.greeting) * this.width;
      const near = (leaf.x + leaf.y * 0.3 - front) / (this.width * 0.13);
      const push = 0.55 * Math.exp(-near * near);
      ax += push;
      ay -= push * 0.45;
    }
    if (sinceHand < SWAY_MS) {
      const off = Math.hypot(leaf.x - this.lastHand.x, leaf.y - this.lastHand.y) / unit;
      const sway = SWAY * Math.exp(-off * off * 0.2) * (1 - sinceHand / SWAY_MS);
      ax += sway * Math.sin(this.seconds * 2.3 + leaf.phase);
      ay += sway * Math.cos(this.seconds * 1.9 + leaf.phase);
    }
    const all = Math.hypot(ax, ay);
    if (all < 1e-4) return [0, 0];
    const felt = Math.tanh(all) / all;
    return [ax * felt, ay * felt];
  }

  /** The stalk and the tip, each on its own spring, for this many steps. */
  private give({ blades, length, stiff, swing }: Leaf, ax: number, ay: number, steps: number): void {
    const { spring, drag } = this.feel;
    const heavy = blades ? Math.max(0.8, Math.min(1.25, (this.unit / length) ** 0.4)) : 1;
    const stalk = spring * heavy * stiff;
    // The tip is further out and thinner: slower to go, and slower to return.
    const tip = stalk * 0.72;
    const stalkDrag = 2 * drag * stalk;
    const tipDrag = 2.3 * drag * tip;
    for (let i = 0; i < steps; i++) {
      swing.svx += (stalk * stalk * (ax * 1.15 - swing.sx) - stalkDrag * swing.svx) * STEP;
      swing.svy += (stalk * stalk * (ay * 1.15 - swing.sy) - stalkDrag * swing.svy) * STEP;
      swing.sx += swing.svx * STEP;
      swing.sy += swing.svy * STEP;
      const toX = ax * 1.3 + swing.sx * 0.3;
      const toY = ay * 1.3 + swing.sy * 0.3;
      swing.tvx += (tip * tip * (toX - swing.tx) - tipDrag * swing.tvx) * STEP;
      swing.tvy += (tip * tip * (toY - swing.ty) - tipDrag * swing.tvy) * STEP;
      swing.tx += swing.tvx * STEP;
      swing.ty += swing.tvy * STEP;
    }
  }

  /** Whether it has moved enough since it was last drawn for anyone to see. */
  private seen({ swing, shownAt }: Leaf, unseen: number): boolean {
    if (!shownAt) return true;
    const stalk = Math.abs(swing.sx - shownAt.sx) + Math.abs(swing.sy - shownAt.sy);
    const tip = Math.abs(swing.tx - shownAt.tx) + Math.abs(swing.ty - shownAt.ty);
    return stalk * this.feel.turn + tip * this.feel.curl > unseen;
  }

  private draw(leaf: Leaf): void {
    const { feel } = this;
    const { cos, sin, lean, held, scale } = leaf;
    const { sx, sy, tx, ty } = leaf.swing;
    leaf.moved = true;
    leaf.shownAt = { ...leaf.swing };
    if (leaf.shade) {
      // Off the paper: its shadow falls further away.
      const lift = Math.min(1, Math.hypot(tx, ty)) / scale;
      leaf.shade.element.setAttribute(
        "transform",
        `translate(${(1.6 * lift).toFixed(2)} ${(4 * lift).toFixed(2)}) ${leaf.shade.at ?? ""}`,
      );
    }
    if (leaf.blades) {
      // Across the blade it gives; end on, it buckles a little to its own side.
      const across = (x: number, y: number) =>
        cos * y - sin * x + 0.35 * lean * Math.abs(cos * x + sin * y);
      const turn = rad(feel.turn) * Math.tanh(across(sx, sy));
      const curl = rad(feel.curl) * Math.tanh(across(tx, ty));
      for (const blade of leaf.blades) {
        // A shadow is often the leaf's own outline again.
        const same = leaf.blades.find(({ drawn }) => drawn === blade.drawn)!;
        blade.wrote = same === blade ? bend(blade, held, turn, curl) : same.wrote!;
        blade.element.setAttribute("d", blade.wrote);
      }
      return;
    }
    // A flower nods with the air, and its petals fold after it.
    const middle = `${held[0]} ${held[1]}`;
    const nodX = Math.tanh(cos * sx + sin * sy);
    const nodY = Math.tanh(cos * sy - sin * sx);
    const foldX = cos * tx + sin * ty;
    const foldY = cos * ty - sin * tx;
    const reach = (0.075 * this.unit) / scale;
    const twist = feel.turn * 0.45 * nodX * lean;
    leaf.element.setAttribute(
      "transform",
      `translate(${(reach * nodX).toFixed(2)} ${(reach * nodY).toFixed(2)}) rotate(${twist.toFixed(2)} ${middle})`,
    );
    for (const { element, heading } of leaf.petals) {
      const fold = Math.tanh(Math.cos(heading) * foldY - Math.sin(heading) * foldX);
      element.setAttribute("transform", `rotate(${(feel.curl * 0.42 * fold).toFixed(2)} ${middle})`);
    }
  }

  /** Exactly as it was drawn, unless React has drawn it anew since. */
  private settle(leaf: Leaf): void {
    if (!leaf.moved) return;
    leaf.moved = false;
    leaf.shownAt = null;
    for (const blade of leaf.blades ?? []) {
      if (blade.element.getAttribute("d") === blade.wrote) {
        blade.element.setAttribute("d", blade.drawn);
      }
      blade.wrote = null;
    }
    if (!leaf.blades) leaf.element.removeAttribute("transform");
    for (const { element } of leaf.petals) element.removeAttribute("transform");
    if (leaf.shade?.at) leaf.shade.element.setAttribute("transform", leaf.shade.at);
    else leaf.shade?.element.removeAttribute("transform");
  }
}

/**
 * Gives the leaves inside `root` their breeze. `drawn` is what the drawing
 * rests on: when it changes, the leaves are read again. A hand is felt
 * anywhere on the nearest [data-breeze] around the root.
 */
export function useBreeze(
  root: React.RefObject<HTMLElement>,
  drawn: React.DependencyList,
): Pick<Breeze, "puff" | "stir"> {
  const breeze = React.useRef<Breeze | null>(null);
  React.useEffect(() => {
    if (!root.current) return;
    const made = new Breeze(
      root.current,
      root.current.closest<HTMLElement>("[data-breeze]") ?? root.current,
    );
    made.read();
    breeze.current = made;
    return () => {
      made.stop();
      breeze.current = null;
    };
  }, [root]);
  // Before the browser paints, so nothing is seen between two drawings.
  React.useLayoutEffect(() => {
    breeze.current?.read();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, drawn);
  return React.useMemo(
    () => ({
      puff: (at, dx, dy) => breeze.current?.puff(at, dx, dy),
      stir: (at) => breeze.current?.stir(at),
    }),
    [],
  );
}
