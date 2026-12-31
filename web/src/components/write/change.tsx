"use client";

import * as React from "react";
import { useMutation } from "@tanstack/react-query";
import { PenLine } from "lucide-react";
import { AtRisk, FAILED, NO_MODEL } from "@/components/write/notices";
import { SOFT_ACTION } from "@/components/write/styles";
import { changeMessage, parseError } from "@/lib/api";

/** Opens the line for telling Diadi what to change. */
export function ChangeButton({
  open,
  controls,
  disabled = false,
  className = SOFT_ACTION,
  onClick,
}: {
  open: boolean;
  controls: string;
  disabled?: boolean;
  className?: string;
  onClick: () => void;
}) {
  return (
    <button
      type="button"
      aria-expanded={open}
      aria-controls={controls}
      disabled={disabled}
      onClick={onClick}
      className={className}
    >
      <PenLine className="h-4 w-4" aria-hidden="true" />
      Change it
    </button>
  );
}

/** One line to say what to change in a message. What you say there isn't part
 * of the message, and isn't kept. It stays open for the next change. */
export function ChangeLine({
  id,
  partnerId,
  message,
  onChanged,
  onClose,
}: {
  id: string;
  partnerId: string;
  message: string;
  /** False when the message is no longer the one that was changed: it stays as it is. */
  onChanged: (text: string, how: string, was: string) => boolean | void;
  onClose: () => void;
}) {
  const [how, setHow] = React.useState("");
  const [late, setLate] = React.useState(false);
  const line = React.useRef<HTMLInputElement>(null);
  React.useEffect(() => line.current?.focus(), []);
  const change = useMutation({
    mutationFn: (ask: { message: string; how: string }) => changeMessage(partnerId, ask),
    onMutate: () => setLate(false),
    onSuccess: (made, ask) => {
      if (made.status !== "ready" || !made.text || made.text === ask.message) return;
      if (onChanged(made.text, ask.how, ask.message) === false) setLate(true);
      else setHow((now) => (now.trim() === ask.how ? "" : now));
    },
  });
  const made = change.data;
  const same = made?.status === "unchanged" || (made?.status === "ready" && made.text === change.variables?.message);
  return (
    <div id={id} className="mt-3" data-testid="change-it">
      <form
        className="flex items-center gap-2"
        onSubmit={(event) => {
          event.preventDefault();
          if (how.trim() && message.trim() && !change.isPending) {
            change.mutate({ message: message.trim(), how: how.trim() });
          }
        }}
      >
        <input
          ref={line}
          type="text"
          value={how}
          maxLength={300}
          enterKeyHint="go"
          autoComplete="off"
          aria-label="What should change?"
          placeholder="Make it warmer"
          onChange={(event) => setHow(event.target.value)}
          onKeyDown={(event) => {
            if (event.key !== "Escape") return;
            onClose();
            document.querySelector<HTMLElement>(`[aria-controls="${id}"]`)?.focus();
          }}
          className="min-h-11 min-w-0 flex-1 rounded-full border border-input bg-background px-4 text-base focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        />
        <button type="submit" disabled={!how.trim() || !message.trim() || change.isPending} className={SOFT_ACTION}>
          {change.isPending ? "Changing…" : "Apply"}
        </button>
      </form>
      <div role="status" className="text-sm text-muted-foreground">
        {made?.status === "ready" && !same && !late && !change.isPending && <span className="sr-only">Changed.</span>}
        {late && <p className="mt-2">You wrote more meanwhile, so nothing was changed. Press Apply again.</p>}
        {same && <p className="mt-2">Diadi left it as it is. Try saying it another way.</p>}
        {made?.status === "no_model" && <p className="mt-2">{NO_MODEL}</p>}
        {made?.status === "failed" && <p className="mt-2">{FAILED}</p>}
      </div>
      {made?.status === "help" && <AtRisk />}
      {change.isError && (
        <p role="alert" className="mt-2 text-sm text-destructive">
          {parseError(change.error).message}
        </p>
      )}
    </div>
  );
}
