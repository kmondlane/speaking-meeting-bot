"use client";

import * as React from "react";
import { cn } from "@/lib/utils";
import { SafetyResources } from "./safety-help";

/**
 * A private, optional question each person can ask themselves before a call.
 * The answer lives in this component only: it is never sent, stored, logged or
 * put in the address, and it blocks nothing. Keep it that way: the person who
 * set up the call also holds the invite link.
 */
export function SafetyQuestion({
  otherSees,
  className,
}: {
  /** What the other person can tell if this person decides not to have the call. */
  otherSees: string;
  className?: string;
}) {
  const [answer, setAnswer] = React.useState<"yes" | "no" | null>(null);
  const questionId = React.useId();

  return (
    <details className={cn("text-sm text-muted-foreground", className)} data-testid="safety-question">
      <summary className="min-h-11 cursor-pointer py-3 font-medium text-foreground">
        A private question before the call (optional)
      </summary>
      <div className="space-y-3 pb-2 text-left">
        <p id={questionId} className="text-foreground">
          Is there any reason you wouldn&apos;t feel free to speak in this call?
        </p>
        <p>Your answer isn&apos;t saved or shown to anyone.</p>
        <div role="group" aria-labelledby={questionId} className="flex gap-2">
          {(["yes", "no"] as const).map((choice) => (
            <button
              key={choice}
              type="button"
              aria-pressed={answer === choice}
              onClick={() => setAnswer(choice)}
              className={cn(
                "min-h-11 rounded-full px-5 font-medium focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
                answer === choice ? "bg-primary text-primary-foreground" : "bg-muted text-foreground",
              )}
            >
              {choice === "yes" ? "Yes" : "No"}
            </button>
          ))}
        </div>
        {answer === "yes" && (
          <div role="status" className="space-y-3">
            <p className="text-foreground">You don&apos;t have to have this call.</p>
            <p>{otherSees}</p>
            <SafetyResources />
          </div>
        )}
      </div>
    </details>
  );
}
