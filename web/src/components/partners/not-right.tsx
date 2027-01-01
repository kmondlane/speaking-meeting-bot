"use client";

import * as React from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { refreshStatuses } from "@/hooks/use-people-changes";
import { ApiError, clearAtRisk, parseError, statusNotRight, undoStatusNotRight } from "@/lib/api";

/**
 * "This doesn't look right", and Undo, for what Diadi says about the two of
 * you. Only you see that you said it.
 */
export const NOT_RIGHT_BUTTON =
  "inline-flex min-h-11 items-center text-xs font-bold text-secondary hover:underline disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring";

/** Marks (or unmarks) the status or one reason, then fetches it all again. */
function useStatusMark(partnerId: string, itemId: string, marked: boolean) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () => (marked ? undoStatusNotRight : statusNotRight)(partnerId, itemId),
    onSuccess: () => refreshStatuses(queryClient),
  });
}

/** For the status word, or a reason that cites no message: only noted. */
export function NoteNotRight({
  partnerId,
  itemId,
  noted,
  about,
}: {
  partnerId: string;
  itemId: string;
  noted: boolean;
  /** What it is about, for a screen reader. */
  about: string;
}) {
  const mark = useStatusMark(partnerId, itemId, noted);
  return (
    <span className="flex flex-wrap items-center gap-x-3 text-xs text-muted-foreground">
      {noted && <span role="status">Noted. This doesn&apos;t change the status.</span>}
      <button
        type="button"
        aria-label={noted ? `Undo: ${about}` : `This doesn't look right: ${about}`}
        disabled={mark.isPending}
        onClick={() => mark.mutate()}
        className={NOT_RIGHT_BUTTON}
      >
        {noted ? "Undo" : "This doesn't look right"}
      </button>
      {mark.error && (
        <span role="alert" className="text-destructive">
          {parseError(mark.error).message}
        </span>
      )}
    </span>
  );
}

/** For a reason that cites messages: it stops counting. */
export function UncountReason({
  partnerId,
  itemId,
  about,
}: {
  partnerId: string;
  itemId: string;
  about: string;
}) {
  const mark = useStatusMark(partnerId, itemId, false);
  return (
    <span className="block">
      <button
        type="button"
        aria-label={`This doesn't look right: ${about}`}
        disabled={mark.isPending}
        onClick={() => mark.mutate()}
        className={NOT_RIGHT_BUTTON}
      >
        This doesn&apos;t look right
      </button>
      {mark.error && (
        <span role="alert" className="block text-xs text-destructive">
          {parseError(mark.error).message}
        </span>
      )}
    </span>
  );
}

/**
 * For "someone may not be safe": the only way it goes away, so it is asked
 * twice. A read with a newer message in it can bring it back.
 * `seen` is when the read on the page was made. What you are asked about is the
 * one there when you were asked: one that came since isn't cleared unseen.
 */
export function ClearAtRisk({
  partnerId,
  name,
  seen,
  loading,
}: {
  partnerId: string;
  name: string;
  seen: string | null;
  /** The read isn't on the page yet, so there is nothing to answer. */
  loading: boolean;
}) {
  const queryClient = useQueryClient();
  const askedAbout = React.useRef<string | null>(null);
  const [asking, setAsking] = React.useState(false);
  const question = React.useId();
  const opener = React.useRef<HTMLButtonElement>(null);
  const keep = React.useRef<HTMLButtonElement>(null);
  const asked = React.useRef(false);
  // From the press itself: a second one can come before the button is off.
  const sending = React.useRef(false);
  // The button pressed is gone each time, so the keyboard moves on with it.
  React.useEffect(() => {
    if (asking) keep.current?.focus();
    else if (asked.current) opener.current?.focus();
    asked.current = asking;
  }, [asking]);
  const clear = useMutation({
    mutationFn: () => clearAtRisk(partnerId, askedAbout.current),
    // Only what was pressed is sent: a second go could clear what a newer read says.
    retry: false,
    onSuccess: () => refreshStatuses(queryClient),
    onError: (error) => {
      if (!(error instanceof ApiError && error.status === 409)) return;
      // Back to the start, with the newer read on the page to look at first.
      setAsking(false);
      return refreshStatuses(queryClient);
    },
    onSettled: () => {
      sending.current = false;
    },
  });
  const failed = clear.error && (
    <span role="alert" className="block text-xs text-destructive">
      {parseError(clear.error).message}
    </span>
  );
  if (!asking) {
    return (
      <div>
        <button
          ref={opener}
          type="button"
          data-testid="clear-at-risk"
          disabled={loading}
          onClick={() => {
            // Just refused, and the newer read isn't here yet.
            if (sending.current) return;
            askedAbout.current = seen;
            clear.reset();
            setAsking(true);
          }}
          className={NOT_RIGHT_BUTTON}
        >
          Clear this: nobody is at risk
        </button>
        {failed}
      </div>
    );
  }
  return (
    <div className="space-y-1 text-sm" data-testid="clear-at-risk-sure">
      <p id={question}>
        Diadi will read your chat with {name} again, give a status and suggest messages. When a
        newer message comes in, it looks at the whole chat again and may say this again.
      </p>
      <div className="flex flex-wrap gap-x-4">
        <button
          type="button"
          disabled={clear.isPending}
          onClick={() => {
            if (sending.current) return;
            sending.current = true;
            clear.mutate();
          }}
          className={NOT_RIGHT_BUTTON}
        >
          Yes, nobody is at risk
        </button>
        <button
          ref={keep}
          type="button"
          aria-describedby={question}
          disabled={clear.isPending}
          onClick={() => {
            clear.reset();
            setAsking(false);
          }}
          className={NOT_RIGHT_BUTTON}
        >
          Keep it
        </button>
      </div>
      {failed}
    </div>
  );
}

/** A reason that no longer counts, and the way to take that back. */
export function SetAsideReason({
  partnerId,
  itemId,
  message,
}: {
  partnerId: string;
  itemId: string;
  message: string;
}) {
  const undo = useStatusMark(partnerId, itemId, true);
  return (
    <li className="border-l-2 border-border pl-3 text-sm text-muted-foreground" data-testid="set-aside">
      <s>{message}</s>
      <span className="block text-xs" role="status">
        You said this doesn&apos;t look right, so it no longer counts towards the status.
      </span>
      <button
        type="button"
        aria-label={`Undo: ${message}`}
        disabled={undo.isPending}
        onClick={() => undo.mutate()}
        className={NOT_RIGHT_BUTTON}
      >
        Undo
      </button>
      {undo.error && (
        <span role="alert" className="block text-xs text-destructive">
          {parseError(undo.error).message}
        </span>
      )}
    </li>
  );
}
