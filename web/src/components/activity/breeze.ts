import * as React from "react";

/**
 * Lets a hand pass through the leaves of Home's graph. Under the leaves lies
 * one sheet, a point for every day of the grid, each on a spring and tied to
 * its neighbours. The cursor or a finger pushes the sheet the way it's going,
 * as hard as it's quick; the push spreads as a ripple and dies away. A leaf
 * only turns on its stalk by how far the sheet has moved under it.
 *
 * Every leaf answers by the same rule. Nothing here knows a day's status or
 * how busy it was, no leaf changes size or colour, and each comes back to
 * exactly where it was, so the motion says nothing about how things are.
 *
 * It all stops by itself within a few seconds of the last touch, so nothing
 * runs while nobody plays with it. Not a thing moves for people who ask for
 * less motion.
 */

/** How a leaf hangs, in the drawing's own units, from the middle of its box. */
export interface Hold {
  /** Where the stalk is: what the leaf turns on. */
  x: number;
  y: number;
  /** From the stalk to the tip, in radians. Null for a flower, seen from the front. */
  heading: number | null;
}

/** The part of the drawing each day's box shows. */
export const BOX = { width: 27, height: 18 } as const;
/** How much room a day's box keeps clear inside it, across and down. */
export interface Pad {
  x: number;
  y: number;
}

/** The room kept clear inside a day's box on the full graph: px-px and py-[2px]. */
const PAD: Pad = { x: 2, y: 4 };

const ROWS = 7;
const STEP = 1 / 120;
/** How far a leaf turns at most: never so far that it reads as another shape. */
const MAX_TURN = (34 * Math.PI) / 180;
/** The spring back, how soon it settles, and how much neighbours pull. */
const SPRING = 34;
const DRAG = 2.9;
const TIE = 22;
/** Past this the sheet moves no faster, however wild the hand. */
const MAX_SPEED = 8;
/** The sway lasts this long after the last movement, then dies down. */
const SWAY_MS = 2200;
const SWAY = 0.075;
const GUST_SECONDS = 1.3;

class Breeze {
  private cells = 0;
  private weeks = 0;
  private leaves: { element: HTMLElement; hold: Hold; cell: number }[] = [];
  // Where the sheet is and how fast it's going, across and down, for each cell.
  private ux = new Float32Array(0);
  private uy = new Float32Array(0);
  private vx = new Float32Array(0);
  private vy = new Float32Array(0);
  private width = 0;
  private height = 0;

  private hand: { x: number; y: number } | null = null;
  private from: { x: number; y: number } | null = null;
  private movedAt = -Infinity;
  private sway = 0;
  private gust: number | null = null;
  private greeted = false;

  private frame = 0;
  private last = 0;
  private owed = 0;
  private visible = false;
  private readonly still = window.matchMedia("(prefers-reduced-motion: reduce)");
  private readonly undo: (() => void)[] = [];

  constructor(
    private readonly grid: HTMLElement,
    surface: HTMLElement,
    private readonly pad: Pad = PAD,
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
    // sideways is ours (touch-action on the field), or it would go back a page.
    listen("touchstart", () => this.lift());
    listen("touchmove", (event) => {
      const touch = event.touches.length === 1 ? event.touches[0] : undefined;
      if (touch) this.move(touch.clientX, touch.clientY);
      else this.lift();
    });
    listen("touchend", () => this.lift());
    listen("touchcancel", () => this.lift());

    const resized = new ResizeObserver(() => {
      this.width = grid.clientWidth;
      this.height = grid.clientHeight;
    });
    resized.observe(grid);
    const seen = new IntersectionObserver(
      ([entry]) => {
        this.visible = Boolean(entry?.isIntersecting);
        if (!this.visible) return this.rest();
        // One breath of wind the first time it's in view, to say it can move.
        if (!this.greeted && entry!.intersectionRatio >= 0.5 && !this.still.matches) {
          this.greeted = true;
          this.gust = 0;
          this.wake();
        }
      },
      { threshold: [0, 0.5] },
    );
    seen.observe(grid);
    const changed = () => this.rest();
    this.still.addEventListener("change", changed);
    this.undo.push(
      () => resized.disconnect(),
      () => seen.disconnect(),
      () => this.still.removeEventListener("change", changed),
      () => this.rest(),
    );
  }

  /** The days changed (a new message, or midnight): the sheet stays as it is. */
  set(holds: (Hold | null)[], skipped: number, weeks: number): void {
    if (weeks !== this.weeks) {
      this.weeks = weeks;
      this.cells = weeks * ROWS;
      this.ux = new Float32Array(this.cells);
      this.uy = new Float32Array(this.cells);
      this.vx = new Float32Array(this.cells);
      this.vy = new Float32Array(this.cells);
    }
    const before = this.leaves;
    this.leaves = [];
    this.grid.querySelectorAll<HTMLElement>("[data-day]").forEach((day, index) => {
      const hold = holds[index];
      const element = day.firstElementChild;
      if (hold && element instanceof HTMLElement) {
        this.leaves.push({ element, hold, cell: skipped + index });
      }
    });
    const kept = new Set(this.leaves.map(({ element }) => element));
    for (const { element } of before) {
      if (!kept.has(element)) element.removeAttribute("style");
    }
  }

  /** A small push at one day, the way the arrow keys went. */
  puff(cell: number, x: number, y: number): void {
    if (this.still.matches || !this.visible) return;
    const col = Math.floor(cell / ROWS);
    const row = cell % ROWS;
    for (let i = 0; i < this.cells; i++) {
      const away = (Math.floor(i / ROWS) - col) ** 2 + ((i % ROWS) - row) ** 2;
      const share = 3.2 * Math.exp(-away / 1.6);
      this.vx[i]! += share * x;
      this.vy[i]! += share * y;
    }
    this.wake();
  }

  stop(): void {
    this.undo.forEach((undo) => undo());
  }

  private move(clientX: number, clientY: number): void {
    if (this.still.matches || !this.visible) return;
    const box = this.grid.getBoundingClientRect();
    this.hand = { x: clientX - box.left, y: clientY - box.top };
    // Where it came in is where it starts: no push for getting here.
    this.from ??= this.hand;
    this.movedAt = performance.now();
    this.wake();
  }

  private lift(): void {
    this.hand = null;
    this.from = null;
  }

  private wake(): void {
    if (this.frame || !this.visible) return;
    this.last = performance.now();
    this.owed = 0;
    for (const { element } of this.leaves) element.style.willChange = "transform";
    this.frame = requestAnimationFrame(this.tick);
  }

  /** Every leaf back where it belongs, and nothing running. */
  private rest(): void {
    cancelAnimationFrame(this.frame);
    this.frame = 0;
    this.gust = null;
    this.sway = 0;
    this.lift();
    for (const sheet of [this.ux, this.uy, this.vx, this.vy]) sheet.fill(0);
    for (const { element } of this.leaves) {
      element.style.transform = "";
      element.style.willChange = "";
    }
  }

  private readonly tick = (now: number): void => {
    // Coming back to the tab, or after a slow frame, it doesn't catch up.
    const passed = Math.min(Math.max(now - this.last, 0) / 1000, 0.05);
    this.last = now;
    this.push();
    this.owed += passed;
    while (this.owed >= STEP) {
      this.step();
      this.owed -= STEP;
    }
    const swaying = now - this.movedAt < SWAY_MS ? 1 : 0;
    this.sway += (swaying - this.sway) * Math.min(1, passed * 2.4);

    let most = this.gust === null ? this.sway * SWAY : 1;
    for (let i = 0; i < this.cells; i++) {
      most = Math.max(
        most,
        Math.abs(this.ux[i]!),
        Math.abs(this.uy[i]!),
        Math.abs(this.vx[i]!) * 0.2,
        Math.abs(this.vy[i]!) * 0.2,
      );
    }
    // Under a fifth of a degree nobody sees it stop.
    if (most < 0.005 && !swaying) return this.rest();
    this.draw(now / 1000);
    this.frame = requestAnimationFrame(this.tick);
  };

  /** The hand's way since the last frame, given to the sheet around it. */
  private push(): void {
    const { hand, from } = this;
    if (!hand || !from) return;
    this.from = hand;
    const dx = hand.x - from.x;
    const dy = hand.y - from.y;
    const far = Math.hypot(dx, dy);
    if (far < 0.01) return;
    const cellWidth = this.width / this.weeks;
    const cellHeight = this.height / ROWS;
    const reach = Math.max(30, (cellWidth + cellHeight) * 0.46);
    // The whole way counts for where it passed, but only so much for how hard.
    const strength = (4.4 / reach) * Math.min(1, (2.4 * reach) / far);
    for (let i = 0; i < this.cells; i++) {
      const x = (Math.floor(i / ROWS) + 0.5) * cellWidth;
      const y = ((i % ROWS) + 0.5) * cellHeight;
      const along = Math.max(
        0,
        Math.min(1, ((x - from.x) * dx + (y - from.y) * dy) / (far * far)),
      );
      const offX = x - from.x - along * dx;
      const offY = y - from.y - along * dy;
      const off = Math.hypot(offX, offY);
      if (off > reach * 3) continue;
      const share = strength * Math.exp(-(off * off) / (2 * reach * reach));
      // Mostly along with the hand, and a little out of its way.
      const part = off > 1 ? (0.4 * far * Math.min(1, off / reach)) / off : 0;
      const vx = this.vx[i]! + share * (dx + part * offX);
      const vy = this.vy[i]! + share * (dy + part * offY);
      const over = Math.max(1, Math.hypot(vx, vy) / MAX_SPEED);
      this.vx[i] = vx / over;
      this.vy[i] = vy / over;
    }
  }

  private step(): void {
    const { ux, uy, vx, vy, cells } = this;
    let front = 0;
    if (this.gust !== null) {
      this.gust += STEP / GUST_SECONDS;
      front = (-0.2 + 1.4 * this.gust) * this.weeks;
      if (this.gust >= 1) this.gust = null;
    }
    for (let i = 0; i < cells; i++) {
      const row = i % ROWS;
      let pullX = 0;
      let pullY = 0;
      // Past the edge there's nothing to pull, so a ripple runs out there.
      const tie = (j: number) => {
        pullX += ux[j]! - ux[i]!;
        pullY += uy[j]! - uy[i]!;
      };
      if (row > 0) tie(i - 1);
      if (row < ROWS - 1) tie(i + 1);
      if (i >= ROWS) tie(i - ROWS);
      if (i + ROWS < cells) tie(i + ROWS);
      let ax = TIE * pullX - SPRING * ux[i]! - DRAG * vx[i]!;
      let ay = TIE * pullY - SPRING * uy[i]! - DRAG * vy[i]!;
      if (this.gust !== null) {
        const near = ((i - row) / ROWS + row * 0.25 - front) / 1.9;
        const wind = 11 * Math.exp(-near * near);
        ax += wind;
        ay -= wind * 0.45;
      }
      vx[i]! += ax * STEP;
      vy[i]! += ay * STEP;
    }
    for (let i = 0; i < cells; i++) {
      ux[i]! += vx[i]! * STEP;
      uy[i]! += vy[i]! * STEP;
    }
  }

  private draw(seconds: number): void {
    const unit = Math.min(
      (this.width / this.weeks - this.pad.x) / BOX.width,
      (this.height / ROWS - this.pad.y) / BOX.height,
    );
    for (const { element, hold, cell } of this.leaves) {
      const wave = seconds * 1.5 - Math.floor(cell / ROWS) * 0.55 - (cell % ROWS) * 0.4;
      const x = this.ux[cell]! + this.sway * SWAY * Math.sin(wave);
      const y = this.uy[cell]! + this.sway * SWAY * 0.7 * Math.cos(wave * 0.8);
      // Its tip swings towards where the push goes. One that already points
      // that way has nowhere to swing, so it's also carried along a little.
      const swing =
        hold.heading === null
          ? x * 0.7
          : Math.cos(hold.heading) * y - Math.sin(hold.heading) * x;
      const turn = MAX_TURN * Math.tanh(swing);
      const carry = unit * (hold.heading === null ? 3.4 : 2.2);
      const cos = Math.cos(turn);
      const sin = Math.sin(turn);
      const px = hold.x * unit;
      const py = hold.y * unit;
      const tx = px - cos * px + sin * py + carry * Math.tanh(x);
      const ty = py - sin * px - cos * py + carry * Math.tanh(y);
      element.style.transform = `matrix(${cos.toFixed(4)},${sin.toFixed(4)},${(-sin).toFixed(4)},${cos.toFixed(4)},${tx.toFixed(2)},${ty.toFixed(2)})`;
    }
  }
}

/**
 * Gives a grid of days its breeze. `holds` has each day's leaf, or null for a
 * day without one; the first day sits `skipped` rows down. A hand is felt
 * anywhere on the nearest [data-breeze] around the grid. `pad` is the room each
 * day's box keeps clear, when it isn't the full graph's.
 */
export function useBreeze(
  grid: React.RefObject<HTMLElement | null>,
  holds: (Hold | null)[],
  skipped: number,
  weeks: number,
  pad?: Pad,
): { puff: (cell: number, x: number, y: number) => void } {
  const breeze = React.useRef<Breeze | null>(null);
  React.useEffect(() => {
    if (!grid.current) return;
    const made = new Breeze(
      grid.current,
      grid.current.closest<HTMLElement>("[data-breeze]") ?? grid.current,
      pad,
    );
    breeze.current = made;
    return () => {
      made.stop();
      breeze.current = null;
    };
    // The room is fixed for a grid.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [grid]);
  React.useEffect(() => {
    breeze.current?.set(holds, skipped, weeks);
  }, [holds, skipped, weeks]);
  return React.useMemo(
    () => ({ puff: (cell, x, y) => breeze.current?.puff(cell, x, y) }),
    [],
  );
}
