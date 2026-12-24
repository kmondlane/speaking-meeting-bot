"use client";

import * as React from "react";
import { useQuery } from "@tanstack/react-query";
import { SafetyQuestion } from "@/components/safety/safety-question";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { inviteeActivity } from "./activity-selector";
import { DEFAULT_STEP_IN, STEP_IN_QUESTION, StepInFields } from "./step-in-choice";
import {
  RecordingCheckbox,
  RecordingDeletion,
  RecordingFacts,
  RecordingTermsFacts,
  RememberCheckbox,
} from "./recording-agreement";
import { getAccount } from "@/lib/api/auth";
import { cn } from "@/lib/utils";
import type { RecordingTerms, StepInChoice } from "@/lib/api/types";
import type { CallKind, FacilitatorActivity } from "@/types/talk";

interface ConsentFormProps {
  inviterName: string;
  goal: string;
  scheduledAt?: string;
  durationMinutes: number;
  meetingUrl?: string;
  /** How active Diadi is, on a call set up before both people were asked. */
  activity?: FacilitatorActivity;
  /** Whether this call asks you when Diadi may step in (newer calls). */
  asksStepIn?: boolean;
  /** What this call keeps; none on calls set up before there was a choice. */
  terms?: RecordingTerms | null;
  /** Why the last answer didn't go through. */
  failure?: string;
  /** What the call is for. */
  kind?: CallKind;
  onAccept: (inviteeName: string, remember: boolean, stepIn?: StepInChoice[]) => Promise<void>;
  onDecline: () => Promise<void>;
  isSubmitting?: boolean;
  className?: string;
}

/**
 * ConsentForm is the invited person's yes or no to a call: what it is about,
 * what Diadi does and what is recorded, with the rest under "More".
 */
export function ConsentForm({
  inviterName,
  goal,
  scheduledAt,
  durationMinutes,
  meetingUrl,
  activity,
  asksStepIn = false,
  terms,
  failure,
  kind,
  onAccept,
  onDecline,
  isSubmitting = false,
  className,
}: ConsentFormProps) {
  // Signed in, your account's name is there to start with, until you type.
  const account = useQuery({ queryKey: ["account"], queryFn: getAccount, retry: false });
  const [typedName, setTypedName] = React.useState<string | null>(null);
  const inviteeName = typedName ?? account.data?.name ?? "";
  const fieldId = React.useId();
  const nameId = `invitee-name-${fieldId}`;
  const errorId = `name-error-${fieldId}`;
  const [error, setError] = React.useState("");
  // Ticked for what is on screen: if what's kept changes, it unticks.
  const termsKey = terms?.key ?? "";
  const [tickedFor, setTickedFor] = React.useState<string | null>(null);
  const recordingAgreed = tickedFor === termsKey;
  const [recordingError, setRecordingError] = React.useState("");
  const recordingErrorId = `recording-error-${fieldId}`;
  // Optional, and never ticked for them.
  const [remember, setRemember] = React.useState(false);
  // Their own answer: the other person's is never shown.
  const [stepIn, setStepIn] = React.useState<StepInChoice[]>(DEFAULT_STEP_IN);

  const handleAccept = async (e: React.FormEvent) => {
    e.preventDefault();
    setError("");
    setRecordingError("");

    if (!inviteeName.trim()) {
      setError("Please enter your name to continue");
      return;
    }

    if (!recordingAgreed) {
      setRecordingError("To accept, tick the box to agree to the recording. If you don't agree, you can decline.");
      return;
    }

    await onAccept(inviteeName.trim(), remember, asksStepIn ? stepIn : undefined);
  };

  const formatSchedule = () => {
    if (!scheduledAt) return `${durationMinutes} minutes`;

    const date = new Date(scheduledAt);
    const now = new Date();
    const isToday = date.toDateString() === now.toDateString();

    const timeStr = date.toLocaleTimeString([], {
      hour: "numeric",
      minute: "2-digit",
    });

    if (isToday) {
      return `Today @ ${timeStr} (${durationMinutes}m)`;
    }

    const dateStr = date.toLocaleDateString([], {
      weekday: "short",
      month: "short",
      day: "numeric",
    });

    return `${dateStr} @ ${timeStr} (${durationMinutes}m)`;
  };

  return (
    <div className={cn("w-full max-w-lg", className)}>
      <Card>
        <CardHeader className="space-y-3 text-center">
          <CardTitle className="text-xl">{inviterName} wants to talk about</CardTitle>
          {/* Their words, as they wrote them. */}
          <blockquote className="border-l-4 border-secondary pl-4 text-left font-serif italic text-foreground">
            &ldquo;{goal}&rdquo;
          </blockquote>
          <CardDescription>{formatSchedule()}</CardDescription>
        </CardHeader>

        <CardContent className="space-y-4">
          {/* What Diadi does, for someone who has never had it on a call */}
          <div className="space-y-2 text-sm leading-relaxed" data-testid="what-facilitated-means">
            <p>Diadi, an AI, joins the two of you on the call. It doesn&apos;t take sides.</p>
            {asksStepIn ? (
              <p>It stays quiet unless you call on it, or you both let it step in. You choose below.</p>
            ) : (
              <p>{inviteeActivity(activity, kind)}</p>
            )}
            <p>
              Either of you can pause Diadi or end the call. Pausing doesn&apos;t stop the recording;
              ending the call in Diadi does.
            </p>
          </div>
          <p className="text-sm text-muted-foreground">
            You can each prepare privately. {inviterName} may keep their own notes and see more on
            their side.
          </p>

          {/* Name Input */}
          <form onSubmit={handleAccept} className="space-y-4">
            <div className="space-y-2">
              <Label htmlFor={nameId}>Your Name</Label>
              <Input
                id={nameId}
                placeholder="Enter your name"
                value={inviteeName}
                autoComplete="name"
                onChange={(e) => setTypedName(e.target.value)}
                disabled={isSubmitting}
                aria-describedby={error ? errorId : undefined}
              />
              {error && (
                <p id={errorId} className="text-sm text-destructive">
                  {error}
                </p>
              )}
            </div>

            {asksStepIn && (
              <fieldset className="space-y-3 rounded-lg border border-border p-3">
                <legend className="px-1 text-sm font-medium">{STEP_IN_QUESTION}</legend>
                <StepInFields value={stepIn} onChange={setStepIn} disabled={isSubmitting} />
              </fieldset>
            )}

            {/* What is recorded and who holds it stays in view: agreeing has to be informed. */}
            {terms ? (
              <RecordingTermsFacts terms={terms} className="rounded-lg border border-border p-3" />
            ) : (
              <RecordingFacts short className="rounded-lg border border-border p-3" />
            )}

            {/* Agreeing to the recording is its own choice, never ticked for you */}
            <div className="space-y-2">
              <RecordingCheckbox
                checked={recordingAgreed}
                onChange={(checked) => setTickedFor(checked ? termsKey : null)}
                disabled={isSubmitting}
                describedBy={recordingError ? recordingErrorId : undefined}
              />
              {recordingError && (
                <p id={recordingErrorId} role="alert" className="text-sm text-destructive">
                  {recordingError}
                </p>
              )}
            </div>

            <RememberCheckbox checked={remember} onChange={setRemember} disabled={isSubmitting} />

            <SafetyQuestion
              otherSees={`${inviterName} can't see this question or your answer. They can see if you decline: the call shows as archived to them.`}
            />
            {failure && (
              <p role="alert" className="text-sm text-destructive">
                {failure}
              </p>
            )}

            {/* Actions */}
            <div className="flex flex-col gap-3">
              <Button
                type="submit"
                variant="secondary"
                size="lg"
                disabled={isSubmitting}
                className="w-full"
              >
                {isSubmitting ? "Processing..." : "Accept"}
              </Button>

              <button
                type="button"
                onClick={onDecline}
                disabled={isSubmitting}
                className="text-sm text-muted-foreground hover:text-foreground transition-colors underline underline-offset-4"
              >
                Decline
              </button>
            </div>
          </form>

          <details className="text-sm text-muted-foreground">
            <summary className="min-h-11 cursor-pointer py-3 font-medium text-foreground">More</summary>
            <div className="space-y-2">
              {!terms && <RecordingDeletion />}
              <p>
                {!terms && "Diadi\u2019s own server doesn\u2019t hold the recording. "}
                {terms ? "Diadi also keeps" : "It keeps"} the call&apos;s details and a short
                summary until the call is deleted.
              </p>
              {meetingUrl && /^https?:\/\//i.test(meetingUrl) && (
                <p>
                  <a
                    href={meetingUrl}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex min-h-11 items-center text-secondary hover:underline"
                  >
                    Open Meeting Link
                  </a>
                </p>
              )}
            </div>
          </details>
        </CardContent>
      </Card>
    </div>
  );
}
