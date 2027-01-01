"use client";

import * as React from "react";
import { keyOf, type Placed } from "./order";

/** Away this long, you aren't in the middle of reading any more. */
const AWAY_MS = 60_000;
/** Answers from before this may still be in the order of the day before. */
const NEW_DAY_MS = 60_000;

/**
 * Keeps the feed still while you read it. Home asks again every minute, and
 * live sync more often; the cards you have stay where they are, with their
 * newest words, and one that is done goes. What came since waits (`fresh`)
 * until you ask for it with `settle`, or come back to the page.
 *
 * The order is taken from the first answer since the page opened, not from
 * what was kept of the last visit. It holds for a day: what was for tomorrow is
 * for today after midnight, so on a page left in view it is taken again from
 * the new day's answers. `today` is when the reader's day started.
 */
export function useSteady(
  ranked: Placed[],
  answeredAt: number,
  today: number,
  refetch: () => unknown,
) {
  const [since, setSince] = React.useState(() => Date.now());
  const [order, setOrder] = React.useState<string[] | null>(null);
  const [day, setDay] = React.useState(today);
  if (day !== today) {
    setDay(today);
    // A minute into it, in case the server's clock is a little behind.
    setSince(today + NEW_DAY_MS);
    setOrder(null);
  } else if (order === null && answeredAt > since) {
    setOrder(ranked.map(keyOf));
  }

  React.useEffect(() => {
    let left: number | null = null;
    const onChange = () => {
      if (document.hidden) {
        left = Date.now();
        return;
      }
      if (left !== null && Date.now() - left > AWAY_MS) {
        setSince(Date.now());
        setOrder(null);
        void refetch();
      }
      left = null;
    };
    document.addEventListener("visibilitychange", onChange);
    return () => document.removeEventListener("visibilitychange", onChange);
  }, [refetch]);

  const settle = React.useCallback(() => setOrder(ranked.map(keyOf)), [ranked]);

  return React.useMemo(() => {
    if (order === null) return { shown: ranked, fresh: [], settle };
    const byKey = new Map(ranked.map((placed) => [keyOf(placed), placed]));
    const known = new Set(order);
    return {
      shown: order.flatMap((key) => byKey.get(key) ?? []),
      fresh: ranked.filter((placed) => !known.has(keyOf(placed))),
      settle,
    };
  }, [ranked, order, settle]);
}
