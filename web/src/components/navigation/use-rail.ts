"use client";

import * as React from "react";
import { RAIL_KEY } from "./rail-script";

/** Wide enough to open by itself. Keep in step with "rail-open" in tailwind.config.ts. */
const WIDE = "(min-width: 1400px)";

/** Whether the side rail is open, and the switch for it (also Ctrl+B or Cmd+B). */
export function useRail(): { open: boolean; toggle: () => void } {
  const [open, setOpen] = React.useState(false);

  const read = React.useCallback(() => {
    const chosen = document.documentElement.dataset.rail;
    return chosen ? chosen === "open" : window.matchMedia(WIDE).matches;
  }, []);

  const toggle = React.useCallback(() => {
    const next = read() ? "closed" : "open";
    document.documentElement.dataset.rail = next;
    setOpen(next === "open");
    try {
      localStorage.setItem(RAIL_KEY, next);
    } catch {
      // Storage is off: the choice lasts until the page is reloaded.
    }
  }, [read]);

  React.useEffect(() => {
    const update = () => setOpen(read());
    update();
    const wide = window.matchMedia(WIDE);
    wide.addEventListener("change", update);
    return () => wide.removeEventListener("change", update);
  }, [read]);

  React.useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key.toLowerCase() !== "b" || !(event.ctrlKey || event.metaKey)) return;
      if (event.shiftKey || event.altKey || event.repeat) return;
      // No rail on a phone, so the keys stay the browser's.
      if (!window.matchMedia("(min-width: 768px)").matches) return;
      event.preventDefault();
      toggle();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [toggle]);

  return { open, toggle };
}
