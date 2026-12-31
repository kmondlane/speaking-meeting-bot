/** What Diadi says when it can't write something. */
export const NO_MODEL = "Diadi can't write suggestions on this server right now.";
export const FAILED = "Diadi couldn't do that just now. Try again in a moment.";

export function AtRisk() {
  return (
    <p className="mt-3 rounded-2xl bg-muted/60 px-4 py-3 text-sm text-foreground" data-testid="draft-help">
      This sounds hard, and it isn&apos;t something Diadi should draft a message for. If you ever
      feel unsafe with someone, talk to a person you trust or a local support line. Diadi is not a
      crisis service.
    </p>
  );
}
