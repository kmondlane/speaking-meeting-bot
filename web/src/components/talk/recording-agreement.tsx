"use client";

import * as React from "react";
import { useMutation } from "@tanstack/react-query";
import { Check, Disc } from "lucide-react";
import { Button } from "@/components/ui/button";
import { parseError } from "@/lib/api";
import { agreeToRecording } from "@/lib/api/talks";
import type { RecordingTerms } from "@/lib/api/types";
import { cn } from "@/lib/utils";

/** What a call with a recording choice keeps, as the server words it. */
export function RecordingTermsFacts({
  terms,
  className,
}: {
  terms: RecordingTerms;
  className?: string;
}) {
  return (
    <div className={cn("space-y-2 text-sm text-muted-foreground", className)} data-testid="recording-facts">
      <p className="flex items-center gap-2 font-medium text-foreground">
        <Disc className="h-4 w-4 shrink-0" aria-hidden="true" />
        {terms.title}
      </p>
      {terms.facts.map((fact) => (
        <p key={fact}>{fact}</p>
      ))}
    </div>
  );
}

/**
 * What happens to the recording of a call set up without a choice. Say only what is so: MeetingBaas makes
 * and holds it (docs/diadi-recording.md), and how long it keeps it depends on
 * our plan there, so no number of days is given here.
 */
export function RecordingFacts({ className, short }: { className?: string; short?: boolean }) {
  return (
    <div className={cn("space-y-2 text-sm text-muted-foreground", className)} data-testid="recording-facts">
      <p className="flex items-center gap-2 font-medium text-foreground">
        <Disc className="h-4 w-4 shrink-0" aria-hidden="true" />
        This call is recorded and transcribed
      </p>
      <p>
        MeetingBaas, the service that brings Diadi into your meeting, records the picture and sound and
        has what is said transcribed. It holds the recording and transcript
        {short
          ? ", and the people who run Diadi can open them. AI services also process what is said, so Diadi can listen and speak."
          : "; Diadi\u2019s own server doesn\u2019t. The people who run Diadi can open them."}
      </p>
      {!short && <RecordingDeletion />}
    </div>
  );
}

/** When the recording goes. */
export function RecordingDeletion() {
  return (
    <p>
      If the person who set up this call deletes it in Diadi, Diadi has MeetingBaas delete them too.
      Deleting their account may do the same. Otherwise MeetingBaas deletes them on its own schedule.
    </p>
  );
}

export interface TickBoxProps {
  checked: boolean;
  onChange: (checked: boolean) => void;
  disabled?: boolean;
  describedBy?: string;
}

/** The box you tick yourself: it never starts ticked. */
export function RecordingCheckbox(props: TickBoxProps) {
  return (
    <TickBox {...props}>
      I agree that this call is recorded and transcribed. If anyone else will join, I&apos;ll tell them
      first.
    </TickBox>
  );
}

/** "Remember our calls": a choice of its own, never needed for the recording one. */
export function RememberCheckbox(props: TickBoxProps) {
  return (
    <TickBox {...props}>
      <span className="font-medium">Remember our calls (optional)</span>
      <span className="block text-muted-foreground">
        Diadi counts this call towards how things are going between you, only if you both tick it.
      </span>
    </TickBox>
  );
}

/** A tick box with a 44x44 tap target. */
export function TickBox({
  checked,
  onChange,
  disabled,
  describedBy,
  children,
}: TickBoxProps & { children: React.ReactNode }) {
  const id = React.useId();
  return (
    // The real checkbox is a 44x44 tap target laid, unseen, over the 20px box drawn beside it.
    <div className="relative flex items-start gap-3 text-left">
      <input
        id={id}
        type="checkbox"
        checked={checked}
        disabled={disabled}
        aria-describedby={describedBy}
        onChange={(event) => onChange(event.target.checked)}
        className="peer absolute -left-3 -top-2.5 z-10 h-11 w-11 cursor-pointer opacity-0"
      />
      <span
        aria-hidden="true"
        className={cn(
          "mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-sm border transition-colors peer-focus-visible:ring-2 peer-focus-visible:ring-ring peer-focus-visible:ring-offset-2",
          checked ? "border-primary bg-primary text-primary-foreground" : "border-muted-foreground bg-background",
        )}
      >
        {checked && <Check className="h-3.5 w-3.5" strokeWidth={3} />}
      </span>
      <label htmlFor={id} className="cursor-pointer text-sm">
        {children}
      </label>
    </div>
  );
}

/**
 * One person's agreement to the recording, before the call can start: the
 * person who set the call up, or a partner who accepted before Diadi asked.
 * "Remember our calls" is asked beside it, and shown as it stands once on.
 */
export function RecordingAgreement({
  talkId,
  inviteToken,
  agreed,
  onAgreed,
  terms,
  remembered = false,
}: {
  talkId: string;
  inviteToken?: string;
  agreed: boolean;
  /** "Remember our calls" is already on for your side of this call. */
  remembered?: boolean;
  /** Called after agreeing, and when what was read may be out of date. */
  onAgreed: () => void;
  terms?: RecordingTerms | null;
}) {
  // A tick and an agreement count only for what was on screen at the time.
  const key = terms?.key ?? "";
  const [tickedFor, setTickedFor] = React.useState<string | null>(null);
  const ticked = tickedFor === key;
  const [remember, setRemember] = React.useState(false);
  const agree = useMutation({
    mutationFn: (read: string) =>
      agreeToRecording(talkId, inviteToken, read || undefined, remember),
    onSuccess: onAgreed,
    onError: onAgreed,
  });
  const done = agreed || (agree.isSuccess && agree.variables === key);
  const rememberOn = remembered || (agree.isSuccess && remember);
  const rememberLine = (
    <p className="text-sm" data-testid="remember-on">
      &ldquo;Remember our calls&rdquo; is on for you. This call counts towards how things are going
      between you only if you both choose it.
    </p>
  );

  return (
    <section
      aria-label="Recording"
      className="space-y-4 rounded-card border bg-card p-4 text-left"
      data-testid="recording-agreement"
    >
      {terms ? <RecordingTermsFacts terms={terms} /> : <RecordingFacts />}
      {done ? (
        <>
          <p className="flex items-center gap-2 text-sm" role="status">
            <Check className="h-4 w-4 text-status-active" aria-hidden="true" />
            You&apos;ve agreed to this.
          </p>
          {rememberOn && rememberLine}
        </>
      ) : (
        <>
          <RecordingCheckbox
            checked={ticked}
            onChange={(checked) => setTickedFor(checked ? key : null)}
            disabled={agree.isPending}
          />
          {remembered ? (
            rememberLine
          ) : (
            <RememberCheckbox checked={remember} onChange={setRemember} disabled={agree.isPending} />
          )}
          <Button
            type="button"
            variant="outline"
            disabled={!ticked || agree.isPending}
            onClick={() => agree.mutate(key)}
          >
            Agree
          </Button>
          <p className="text-xs text-muted-foreground">The call can&apos;t start until you both agree.</p>
        </>
      )}
      {agree.isError && (
        <p role="alert" className="text-sm text-status-error">
          {parseError(agree.error).message}
        </p>
      )}
    </section>
  );
}
