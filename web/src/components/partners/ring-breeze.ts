import * as React from "react";

/**
 * Lets a hand pass through the wreaths on People, the way it does through the
 * leaves on Home (activity/breeze.ts, whose numbers these are). There the
 * leaves lie on one sheet of springs; here each wreath has its own, joined up
 * into a loop. The cursor or a finger pushes the loop the way it's going, the
 * push runs round it as a ripple and dies away, and a leaf only turns on its
 * stalk by how far the loop has moved under it. Going round inside a wreath
 * takes its leaves along.
 *
 * Every leaf answers by the same rule, whatever its status: none changes size
 * or colour, and each comes back to exactly where it was.
 *
 * Only wreaths that a hand has reached run, and each stops by itself within a
 * few seconds. Nothing moves for people who ask for less motion.
 *
 * What it looks for: a wreath's [data-ring], drawn in a 200 by 200 box, and in
 * it [data-leaf="x y heading"], where a leaf is held and which way it points
 * in degrees (a flower has no heading), with a [data-shade="n"] for the shadow
 * of the nth leaf.
 */

const CENTRE = 100;
const RADIUS = 72;
/** Points on the loop: about as far apart as two leaves. */
const POINTS = 20;

// Home's own, so both pages feel the same (activity/breeze.ts).
const STEP = 1 / 120;
const MAX_TURN = 34;
const SPRING = 34;
const DRAG = 2.9;
const MAX_SPEED = 8;
const SWAY_MS = 2200;
const SWAY = 0.075;
const GUST_SECONDS = 1.3;
/** A point here has two neighbours, not four, and they're closer by. */
const TIE = 60;

const rad = (degrees: number) => (degrees * Math.PI) / 180;

interface Leaf {
  elements: Element[];
  x: number;
  y: number;
  /** Null for a flower, seen from the front. */
  heading: number | null;
  /** Where on the loop it is, in points. */
  place: number;
}

interface Ring {
  element: SVGSVGElement;
  leaves: Leaf[];
  /** Where the loop is and how fast it's going, across and down, at each point. */
  ux: Float32Array;
  uy: Float32Array;
  vx: Float32Array;
  vy: Float32Array;
  /** On the screen, from the section's corner. No radius when it isn't shown. */
  x: number;
  y: number;
  radius: number;
  sway: number;
  movedAt: number;
  moving: boolean;
}

class RingBreeze {
  private rings: Ring[] = [];
  private width = 1;
  private pointer: { x: number; y: number } | null = null;
  private from: { x: number; y: number } | null = null;
  private gust: number | null = null;
  private greeted = false;
  private frame = 0;
  private last = 0;
  private owed = 0;
  private visible = false;
  private readonly still = window.matchMedia("(prefers-reduced-motion: reduce)");
  private readonly undo: (() => void)[] = [];

  constructor(private readonly root: HTMLElement) {
    const listen = <K extends keyof HTMLElementEventMap>(
      type: K,
      handler: (event: HTMLElementEventMap[K]) => void,
    ) => {
      root.addEventListener(type, handler, { passive: true });
      this.undo.push(() => root.removeEventListener(type, handler));
    };
    listen("pointermove", (event) => {
      if (event.pointerType !== "touch") this.move(event.clientX, event.clientY);
    });
    listen("pointerleave", () => this.lift());
    // A finger is followed by its touches, which only watch, so the page
    // scrolls as it always does. Going sideways is ours (touch-action on the
    // wreaths), or it would go back a page.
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
        // One breath of wind the first time they're in view, as on Home.
        if (!this.greeted && entry!.intersectionRatio >= 0.5 && !this.still.matches) {
          this.greeted = true;
          this.gust = 0;
          this.wake();
        }
      },
      { threshold: [0, 0.5] },
    );
    seen.observe(root);
    const resized = new ResizeObserver(() => this.measure());
    resized.observe(root);
    const changed = () => this.rest();
    this.still.addEventListener("change", changed);
    this.undo.push(
      () => seen.disconnect(),
      () => resized.disconnect(),
      () => this.still.removeEventListener("change", changed),
      () => this.rest(),
    );
  }

  /** The wreaths were drawn, or drawn again: each loop goes on as it was. */
  read(): void {
    const before = new Map(this.rings.map((ring) => [ring.element, ring]));
    this.rings = Array.from(
      this.root.querySelectorAll<SVGSVGElement>("[data-ring]"),
      (element) => {
        const old = before.get(element);
        const ring: Ring = old ?? {
          element,
          leaves: [],
          ux: new Float32Array(POINTS),
          uy: new Float32Array(POINTS),
          vx: new Float32Array(POINTS),
          vy: new Float32Array(POINTS),
          x: 0,
          y: 0,
          radius: 0,
          sway: 0,
          movedAt: -Infinity,
          moving: false,
        };
        for (const leaf of ring.leaves) for (const e of leaf.elements) e.removeAttribute("transform");
        ring.leaves = [];
        element.querySelectorAll("[data-sprig]").forEach((sprig) => {
          const shades = sprig.querySelectorAll("[data-shade]");
          sprig.querySelectorAll<SVGGElement>("[data-leaf]").forEach((leaf, i) => {
            const [x = 0, y = 0, heading] = leaf.dataset.leaf!.split(" ").map(Number);
            const shade = shades[i];
            const angle = Math.atan2(y - CENTRE, x - CENTRE) / (2 * Math.PI);
            ring.leaves.push({
              elements: shade ? [leaf, shade] : [leaf],
              x,
              y,
              heading: heading === undefined ? null : rad(heading),
              place: ((angle + 1) % 1) * POINTS,
            });
          });
        });
        return ring;
      },
    );
    this.measure();
    // In the same frame, so a leaf on the move is never seen at rest.
    for (const ring of this.rings) if (ring.moving) this.draw(ring, this.last / 1000);
  }

  /** A wreath reached with the keyboard goes round a little. */
  stir(at: Element): void {
    if (this.still.matches || !this.visible) return;
    for (const ring of this.rings) {
      if (!at.contains(ring.element)) continue;
      for (let i = 0; i < POINTS; i++) {
        const angle = (i / POINTS) * 2 * Math.PI;
        ring.vx[i]! -= 3.2 * Math.sin(angle);
        ring.vy[i]! += 3.2 * Math.cos(angle);
      }
      ring.moving = true;
    }
    this.wake();
  }

  stop(): void {
    this.undo.forEach((undo) => undo());
  }

  private measure(): void {
    const root = this.root.getBoundingClientRect();
    this.width = root.width || 1;
    for (const ring of this.rings) {
      const box = ring.element.getBoundingClientRect();
      ring.x = box.left + box.width / 2 - root.left;
      ring.y = box.top + box.height / 2 - root.top;
      ring.radius = (box.width * RADIUS) / 200;
    }
  }

  private move(x: number, y: number): void {
    if (this.still.matches || !this.visible) return;
    this.pointer = { x, y };
    this.wake();
  }

  private lift(): void {
    this.pointer = null;
    this.from = null;
  }

  private wake(): void {
    if (this.frame || !this.visible) return;
    this.measure();
    this.last = performance.now();
    this.owed = 0;
    this.frame = requestAnimationFrame(this.tick);
  }

  private rest(): void {
    cancelAnimationFrame(this.frame);
    this.frame = 0;
    this.gust = null;
    this.lift();
    for (const ring of this.rings) this.settle(ring);
  }

  /** Every leaf of a wreath back exactly where it belongs. */
  private settle(ring: Ring): void {
    ring.moving = false;
    ring.sway = 0;
    ring.movedAt = -Infinity;
    for (const loop of [ring.ux, ring.uy, ring.vx, ring.vy]) loop.fill(0);
    for (const { elements } of ring.leaves) {
      for (const element of elements) element.removeAttribute("transform");
    }
  }

  private readonly tick = (now: number): void => {
    // Coming back to the tab, or after a slow frame, it doesn't catch up.
    const passed = Math.min(Math.max(now - this.last, 0) / 1000, 0.05);
    this.last = now;
    this.push(now);
    this.owed += passed;
    const gusting = this.gust !== null;
    if (gusting) for (const ring of this.rings) ring.moving ||= ring.radius > 0;
    while (this.owed >= STEP) {
      this.owed -= STEP;
      if (this.gust !== null) {
        this.gust += STEP / GUST_SECONDS;
        if (this.gust >= 1) this.gust = null;
      }
      for (const ring of this.rings) if (ring.moving) this.step(ring);
    }

    let busy = gusting;
    for (const ring of this.rings) {
      if (!ring.moving) continue;
      const swaying = now - ring.movedAt < SWAY_MS;
      ring.sway += (Number(swaying) - ring.sway) * Math.min(1, passed * 2.4);
      let most = ring.sway * SWAY;
      for (let i = 0; i < POINTS; i++) {
        most = Math.max(
          most,
          Math.abs(ring.ux[i]!),
          Math.abs(ring.uy[i]!),
          Math.abs(ring.vx[i]!) * 0.2,
          Math.abs(ring.vy[i]!) * 0.2,
        );
      }
      // Under a fifth of a degree nobody sees it stop.
      if (most < 0.005 && !swaying && !gusting) {
        this.settle(ring);
        continue;
      }
      busy = true;
      this.draw(ring, now / 1000);
    }
    this.frame = busy ? requestAnimationFrame(this.tick) : 0;
  };

  /** The hand's way since the last frame, given to the loops it passed. */
  private push(now: number): void {
    if (!this.pointer) return;
    const box = this.root.getBoundingClientRect();
    const hand = { x: this.pointer.x - box.left, y: this.pointer.y - box.top };
    // Where it came in is where it starts: no push for getting here.
    const from = this.from ?? hand;
    this.from = hand;
    const dx = hand.x - from.x;
    const dy = hand.y - from.y;
    const far = Math.hypot(dx, dy);
    if (far < 0.01) return;
    for (const ring of this.rings) {
      if (!ring.radius) continue;
      const reach = Math.max(20, ring.radius * 0.45);
      const nearest = (x: number, y: number) =>
        Math.max(0, Math.min(1, ((x - from.x) * dx + (y - from.y) * dy) / (far * far)));
      const t = nearest(ring.x, ring.y);
      const outX = from.x + t * dx - ring.x;
      const outY = from.y + t * dy - ring.y;
      const out = Math.hypot(outX, outY);
      if (out > ring.radius + reach * 2.5) continue;
      ring.moving = true;
      ring.movedAt = now;
      // The whole way counts for where it passed, but only so much for how hard.
      const strength = (4.4 / reach) * Math.min(1, (2.4 * reach) / far);
      // Round the middle it takes the whole wreath along; straight through it doesn't.
      const round =
        out < ring.radius * 1.2 ? (0.3 * strength * (outX * dy - outY * dx)) / ring.radius : 0;
      for (let i = 0; i < POINTS; i++) {
        const angle = (i / POINTS) * 2 * Math.PI;
        const cos = Math.cos(angle);
        const sin = Math.sin(angle);
        const x = ring.x + ring.radius * 1.12 * cos;
        const y = ring.y + ring.radius * 1.12 * sin;
        const along = nearest(x, y);
        const offX = x - from.x - along * dx;
        const offY = y - from.y - along * dy;
        const off = Math.hypot(offX, offY);
        const share = strength * Math.exp(-(off * off) / (2 * reach * reach));
        // Mostly along with the hand, and a little out of its way.
        const part = off > 1 ? (0.4 * far * Math.min(1, off / reach)) / off : 0;
        const vx = ring.vx[i]! + share * (dx + part * offX) - round * sin;
        const vy = ring.vy[i]! + share * (dy + part * offY) + round * cos;
        const over = Math.max(1, Math.hypot(vx, vy) / MAX_SPEED);
        ring.vx[i] = vx / over;
        ring.vy[i] = vy / over;
      }
    }
  }

  private step({ ux, uy, vx, vy, x, radius }: Ring): void {
    const front = this.gust === null ? 0 : -0.2 + 1.4 * this.gust;
    for (let i = 0; i < POINTS; i++) {
      const a = (i + 1) % POINTS;
      const b = (i + POINTS - 1) % POINTS;
      let ax = TIE * (ux[a]! + ux[b]! - 2 * ux[i]!) - SPRING * ux[i]! - DRAG * vx[i]!;
      let ay = TIE * (uy[a]! + uy[b]! - 2 * uy[i]!) - SPRING * uy[i]! - DRAG * vy[i]!;
      if (this.gust !== null) {
        const at = (x + radius * Math.cos((i / POINTS) * 2 * Math.PI)) / this.width;
        const near = (at - front) / 0.146;
        const wind = 11 * Math.exp(-near * near);
        ax += wind;
        ay -= wind * 0.45;
      }
      vx[i]! += ax * STEP;
      vy[i]! += ay * STEP;
    }
    for (let i = 0; i < POINTS; i++) {
      ux[i]! += vx[i]! * STEP;
      uy[i]! += vy[i]! * STEP;
    }
  }

  private draw(ring: Ring, seconds: number): void {
    const { ux, uy, sway } = ring;
    for (const { elements, x, y, heading, place } of ring.leaves) {
      const i = Math.floor(place) % POINTS;
      const j = (i + 1) % POINTS;
      const t = place - Math.floor(place);
      const wave = seconds * 1.5 - place * 0.5;
      const dx = ux[i]! * (1 - t) + ux[j]! * t + sway * SWAY * Math.sin(wave);
      const dy = uy[i]! * (1 - t) + uy[j]! * t + sway * SWAY * 0.7 * Math.cos(wave * 0.8);
      // Its tip swings towards where the push goes. One that already points
      // that way has nowhere to swing, so it's also carried along a little.
      const swing = heading === null ? dx * 0.7 : Math.cos(heading) * dy - Math.sin(heading) * dx;
      const turn = MAX_TURN * Math.tanh(swing);
      const carry = heading === null ? 3.4 : 1.4;
      const moved = `translate(${(carry * Math.tanh(dx)).toFixed(2)} ${(carry * Math.tanh(dy)).toFixed(2)}) rotate(${turn.toFixed(2)} ${x} ${y})`;
      for (const element of elements) element.setAttribute("transform", moved);
    }
  }
}

/**
 * Gives the wreaths inside `root` their breeze. `drawn` is what the drawing
 * rests on: when it changes, the leaves are looked up again.
 */
export function useRingBreeze(
  root: React.RefObject<HTMLElement | null>,
  drawn: React.DependencyList,
): { stir: (at: Element) => void } {
  const breeze = React.useRef<RingBreeze | null>(null);
  React.useEffect(() => {
    if (!root.current) return;
    const made = new RingBreeze(root.current);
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
  return React.useMemo(() => ({ stir: (at) => breeze.current?.stir(at) }), []);
}
