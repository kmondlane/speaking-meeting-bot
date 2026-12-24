"use client";

import * as React from "react";
import { X } from "lucide-react";
import { cn } from "@/lib/utils";
import type { CitedMessage } from "@/lib/api/types";
import { firstNameOf } from "@/components/write/suggestions";

/** The message a draft answers: its id in WhatsApp, and what it said. */
export interface ReplyTarget extends CitedMessage {
  message_id: string;
}

/** The message `id` names, when it is among the quotes that came with it. */
export function replyTarget(
  id: string | null | undefined,
  quotes: Record<string, CitedMessage>,
): ReplyTarget | null {
  const quote = id ? quotes[id] : undefined;
  return id && quote ? { message_id: id, ...quote } : null;
}

const QUOTE_CHARS = 120;

/**
 * What leaves Diadi when you copy a reply or open WhatsApp with it. A
 * WhatsApp link can't say which message it answers, so their words go on
 * top as a WhatsApp quote ("> ..."), on one line.
 */
export function withQuote(text: string, to: ReplyTarget | null): string {
  // Words Diadi doesn't show are never copied out either.
  if (!to || to.text === null) return text;
  const flat = to.text.split(/\s+/).filter(Boolean).join(" ");
  const short = flat.length > QUOTE_CHARS ? `${flat.slice(0, QUOTE_CHARS - 1).trimEnd()}…` : flat;
  return `> ${short}\n${text}`;
}

/** The message being answered, as WhatsApp shows one above a reply. */
export function ReplyQuote({
  to,
  name,
  onRemove,
  className,
}: {
  to: ReplyTarget;
  name: string;
  onRemove?: () => void;
  className?: string;
}) {
  const day = new Date(to.sent_at).toLocaleDateString(undefined, { day: "numeric", month: "short" });
  return (
    <div
      data-testid="reply-to"
      data-message-id={to.message_id}
      className={cn(
        // WhatsApp's own look for a quoted message: a straight bar, clipped by the corners.
        "relative flex items-start gap-2 overflow-hidden rounded-xl bg-primary/5 py-2 pl-4 pr-3 font-sans before:absolute before:inset-y-0 before:left-0 before:w-1 before:bg-primary",
        className,
      )}
    >
      <p className="min-w-0 flex-1 text-sm leading-snug">
        <span className="block text-xs font-bold text-secondary">
          {firstNameOf(name)} · {day}
        </span>
        <span className="line-clamp-3 [overflow-wrap:anywhere]">{to.text}</span>
      </p>
      {onRemove && (
        <button
          type="button"
          onClick={onRemove}
          aria-label="Don't send it as a reply"
          className="-my-2 -mr-2 flex h-11 w-11 shrink-0 items-center justify-center rounded-full text-muted-foreground hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          <X className="h-4 w-4" aria-hidden="true" />
        </button>
      )}
    </div>
  );
}
