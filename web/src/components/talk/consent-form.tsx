"use client";

import * as React from "react";
import { useQuery } from "@tanstack/react-query";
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
import { Shield, Eye, Pause, Lock } from "lucide-react";
import { RecordingCheckbox, RecordingFacts } from "./recording-agreement";
import { getAccount } from "@/lib/api/auth";
import { cn } from "@/lib/utils";

interface ConsentFormProps {
  inviterName: string;
  goal: string;
  scheduledAt?: string;
  durationMinutes: number;
  meetingUrl?: string;
  onAccept: (inviteeName: string) => Promise<void>;
  onDecline: () => Promise<void>;
  isSubmitting?: boolean;
  className?: string;
}

/**
 * ConsentForm handles partner consent for joining a facilitated talk.
 * Displays session details and AI consent explanation before accepting.
 */
export function ConsentForm({
  inviterName,
  goal,
  scheduledAt,
  durationMinutes,
  meetingUrl,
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
  const [recordingAgreed, setRecordingAgreed] = React.useState(false);
  const [recordingError, setRecordingError] = React.useState("");
  const recordingErrorId = `recording-error-${fieldId}`;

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

    await onAccept(inviteeName.trim());
  };

  const formatSchedule = () => {
    if (!scheduledAt) return null;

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
        <CardHeader className="text-center">
          <CardTitle className="text-2xl">Call Details</CardTitle>
          <CardDescription>
            What {inviterName} wants to talk about, and how it will go
          </CardDescription>
        </CardHeader>

        <CardContent className="space-y-6">
          {/* What a Diadi call is, for someone who has never had one */}
          <p className="text-sm leading-relaxed" data-testid="what-facilitated-means">
            This call is facilitated: Diadi, an AI, joins the two of you. It says hello, then mostly
            listens. It speaks when one of you asks it to, or when things get heated or one-sided,
            and afterwards it sums up what you agreed. It doesn&apos;t take sides.
          </p>

          {/* Goal Section */}
          <div className="space-y-2">
            <p className="text-xs font-medium uppercase tracking-wider text-muted-foreground">
              Proposed Aim
            </p>
            <blockquote className="border-l-4 border-secondary pl-4 italic text-foreground font-serif">
              &ldquo;{goal}&rdquo;
            </blockquote>
          </div>

          {/* Schedule & Duration */}
          <div className="flex flex-wrap gap-4 text-sm">
            {scheduledAt && (
              <div className="flex items-center gap-2 text-muted-foreground">
                <svg
                  className="h-4 w-4"
                  fill="none"
                  stroke="currentColor"
                  viewBox="0 0 24 24"
                >
                  <path
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    strokeWidth={2}
                    d="M8 7V3m8 4V3m-9 8h10M5 21h14a2 2 0 002-2V7a2 2 0 00-2-2H5a2 2 0 00-2 2v12a2 2 0 002 2z"
                  />
                </svg>
                <span>{formatSchedule()}</span>
              </div>
            )}
            {!scheduledAt && (
              <div className="flex items-center gap-2 text-muted-foreground">
                <svg
                  className="h-4 w-4"
                  fill="none"
                  stroke="currentColor"
                  viewBox="0 0 24 24"
                >
                  <path
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    strokeWidth={2}
                    d="M12 8v4l3 3m6-3a9 9 0 11-18 0 9 9 0 0118 0z"
                  />
                </svg>
                <span>{durationMinutes} minutes</span>
              </div>
            )}
          </div>

          {/* Meeting Link (if external) */}
          {meetingUrl && /^https?:\/\//i.test(meetingUrl) && (
            <div className="text-sm">
              <a
                href={meetingUrl}
                target="_blank"
                rel="noopener noreferrer"
                className="text-secondary hover:underline inline-flex items-center gap-1"
              >
                <svg
                  className="h-4 w-4"
                  fill="none"
                  stroke="currentColor"
                  viewBox="0 0 24 24"
                >
                  <path
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    strokeWidth={2}
                    d="M10 6H6a2 2 0 00-2 2v10a2 2 0 002 2h10a2 2 0 002-2v-4M14 4h6m0 0v6m0-6L10 14"
                  />
                </svg>
                Open Meeting Link
              </a>
            </div>
          )}

          {/* AI Consent Information */}
          <div className="rounded-lg border border-border bg-muted/50 p-4 space-y-3">
            <p className="text-xs font-medium uppercase tracking-wider text-muted-foreground flex items-center gap-2">
              <Shield className="h-4 w-4" />
              AI Facilitation Notice
            </p>

            <ul className="space-y-2 text-sm text-muted-foreground">
              <li className="flex items-start gap-2">
                <Eye className="h-4 w-4 mt-0.5 shrink-0" />
                <span>An AI will observe your conversation</span>
              </li>
              <li className="flex items-start gap-2">
                <Shield className="h-4 w-4 mt-0.5 shrink-0" />
                <span>BOTH of you see the same information</span>
              </li>
              <li className="flex items-start gap-2">
                <Pause className="h-4 w-4 mt-0.5 shrink-0" />
                <span>
                  Either of you can pause Diadi anytime. Pausing doesn&apos;t stop the recording; ending the
                  call in Diadi does.
                </span>
              </li>
              <li className="flex items-start gap-2">
                <Lock className="h-4 w-4 mt-0.5 shrink-0" />
                <span>
                  Diadi&apos;s own server keeps the call&apos;s details and an AI summary until the call is
                  deleted.
                </span>
              </li>
            </ul>
          </div>

          <RecordingFacts className="rounded-lg border border-border p-4" />

          {/* What else happens to the audio */}
          <p className="text-xs text-muted-foreground text-center">
            For Diadi to listen and speak, the call&apos;s sound also goes to AI providers.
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

            {/* Agreeing to the recording is its own choice, never ticked for you */}
            <div className="space-y-2">
              <RecordingCheckbox
                checked={recordingAgreed}
                onChange={setRecordingAgreed}
                disabled={isSubmitting}
                describedBy={recordingError ? recordingErrorId : undefined}
              />
              {recordingError && (
                <p id={recordingErrorId} role="alert" className="text-sm text-destructive">
                  {recordingError}
                </p>
              )}
            </div>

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
                Decline Privately
              </button>
            </div>
          </form>
        </CardContent>
      </Card>
    </div>
  );
}
