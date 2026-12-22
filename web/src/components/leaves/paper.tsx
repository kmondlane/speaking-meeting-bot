import * as React from "react";
import type { Shape } from "@/components/partners/wreath";

export function Paths({ shapes }: { shapes: Shape[] }) {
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
 * A flower from partners/wreath.ts, marked for the breeze (breeze.ts): each
 * petal can fold on the flower's middle, and its creases go with it. What's
 * inside it as `children` nods along. At rest it looks just the same.
 */
export function Bloom({
  at,
  turn,
  shapes,
  children,
}: {
  at: readonly [x: number, y: number];
  /** The heading of its first petal, in degrees. */
  turn: number;
  shapes: Shape[];
  children?: React.ReactNode;
}) {
  return (
    <g data-bloom={at.join(" ")}>
      {/* Five petals, then the creases of each. */}
      {shapes.slice(0, 10).map((shape, i) => (
        <g key={i} data-petal={turn + (i % 5) * 72}>
          <Paths shapes={[shape]} />
        </g>
      ))}
      <Paths shapes={shapes.slice(10)} />
      {children}
    </g>
  );
}
