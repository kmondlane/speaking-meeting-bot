/** The two buttons used around a message: what Diadi offers, and what sits
 * quietly beside it. 44px tall at every size. */
const ACTION =
  "inline-flex min-h-11 items-center gap-1.5 rounded-full px-4 text-sm font-semibold transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 disabled:pointer-events-none disabled:opacity-50";

export const SOFT_ACTION = `${ACTION} bg-primary/10 text-secondary hover:bg-primary/20`;
export const OUTLINE_ACTION = `${ACTION} border border-border bg-card hover:bg-muted`;

/** A link or button that reads as text. */
export const TEXT_ACTION =
  "inline-flex min-h-11 items-center gap-1.5 rounded-md font-semibold text-secondary hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring";
