"use client";

import * as React from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { refreshStatuses } from "@/hooks/use-people-changes";
import { parseError, statusNotRight, undoStatusNotRight } from "@/lib/api";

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
