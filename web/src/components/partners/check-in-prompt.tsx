"use client";

import * as React from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Heart } from "lucide-react";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardFooter, CardHeader, CardTitle } from "@/components/ui/card";
import { getCheckIn, parseError, recordCheckIn } from "@/lib/api";
import type { CheckInRequest } from "@/lib/api/types";

type Answers = Pick<CheckInRequest, "felt_heard" | "understood" | "progress">;

const SCALE = [
  { value: 1, label: "Not at all" },
  { value: 2, label: "A little" },
  { value: 3, label: "Somewhat" },
  { value: 4, label: "Mostly" },
  { value: 5, label: "Completely" },
];

function ScaleQuestion({
  id,
  question,
  value,
  onChange,
  disabled,
}: {
  id: string;
  question: string;
  value: number | undefined;
  onChange: (value: number) => void;
  disabled: boolean;
}) {
  return (
    <fieldset className="space-y-2">
      <legend id={id} className="text-sm font-medium">
        {question}
      </legend>
      <div role="radiogroup" aria-labelledby={id} className="grid grid-cols-[repeat(5,auto)] gap-1 sm:grid-cols-5">
        {SCALE.map((option) => (
          <button
            key={option.value}
            type="button"
            role="radio"
            aria-checked={value === option.value}
            disabled={disabled}
            onClick={() => onChange(option.value)}
            className={cn(
              "min-h-11 min-[375px]:min-w-11 rounded-lg border px-0 py-2 text-[11px] leading-tight sm:px-1 sm:text-xs transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
              value === option.value ? "border-primary bg-primary text-primary-foreground" : "hover:bg-muted",
            )}
          >
            {option.label}
          </button>
        ))}
      </div>
    </fieldset>
  );
}

interface CheckInPromptProps {
  talkId: string;
  /** Who the person talked with, to word the questions. */
  partnerName: string;
  /** Set when the invited partner checks in from their invite link. */
  inviteToken?: string;
  className?: string;
}

/**
 * CheckInPrompt asks each person three short questions after a talk. The
 * answers feed the pair's health status on the Partners page.
 */
export function CheckInPrompt({ talkId, partnerName, inviteToken, className }: CheckInPromptProps) {
  const queryClient = useQueryClient();
  const [answers, setAnswers] = React.useState<Partial<Answers>>({});
  const [changing, setChanging] = React.useState(false);
  // Whether you already checked in, so the questions don't come back after you answered.
  const earlier = useQuery({
    queryKey: ["check-in", talkId, inviteToken ?? null],
    queryFn: () => getCheckIn(talkId, inviteToken),
  });
  const mutation = useMutation({
    mutationFn: (data: Answers) => recordCheckIn(talkId, { ...data, invite_token: inviteToken }),
    onSuccess: () => {
      setChanging(false);
      queryClient.invalidateQueries({ queryKey: ["partners"] });
      queryClient.invalidateQueries({ queryKey: ["check-in", talkId] });
    },
  });

  const complete =
    answers.felt_heard !== undefined && answers.understood !== undefined && answers.progress !== undefined;
  const set = (key: keyof Answers) => (value: number) => setAnswers((current) => ({ ...current, [key]: value }));

  const done = mutation.isSuccess
    ? mutation.data
    : !changing && earlier.data?.checked_in
      ? earlier.data
      : undefined;

  if (done) {
    return (
      <Card className={cn("text-center", className)}>
        <CardContent className="py-8">
          <Heart className="mx-auto h-10 w-10 text-secondary" aria-hidden="true" />
          <h3 className="mt-4 font-serif text-xl font-semibold">
            {mutation.isSuccess ? "Thanks for checking in" : "You've checked in"}
          </h3>
          <p className="mt-2 text-sm text-muted-foreground">
            {done.check_ins_recorded === 2
              ? "You've both checked in on this call."
              : `Diadi will combine this with ${partnerName}'s answers when they check in.`}
          </p>
          {done.check_ins_recorded < 2 && (
            <Button
              variant="ghost"
              size="sm"
              className="mt-3"
              onClick={() => {
                mutation.reset();
                setAnswers({});
                setChanging(true);
              }}
            >
              Change my answers
            </Button>
          )}
        </CardContent>
      </Card>
    );
  }

  return (
    <Card className={className}>
      <CardHeader>
        <CardTitle className="font-serif text-xl">How did this call feel?</CardTitle>
        <CardDescription>
          Three quick questions. They shape the status you both see for how you two are doing.
          Neither of you sees the other&apos;s answers. Once you&apos;ve both answered, they can&apos;t be
          changed.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-5">
        <ScaleQuestion
          id={`felt-heard-${talkId}`}
          question="I felt heard"
          value={answers.felt_heard}
          onChange={set("felt_heard")}
          disabled={mutation.isPending}
        />
        <ScaleQuestion
          id={`understood-${talkId}`}
          question={`${partnerName} understood what matters to me`}
          value={answers.understood}
          onChange={set("understood")}
          disabled={mutation.isPending}
        />
        <ScaleQuestion
          id={`progress-${talkId}`}
          question="We moved forward"
          value={answers.progress}
          onChange={set("progress")}
          disabled={mutation.isPending}
        />
        {mutation.isError && (
          <p role="alert" className="text-sm text-status-error">
            {parseError(mutation.error).message}
          </p>
        )}
      </CardContent>
      <CardFooter>
        <Button
          className="ml-auto"
          disabled={!complete || mutation.isPending}
          onClick={() => complete && mutation.mutate(answers as Answers)}
        >
          {mutation.isPending ? "Saving..." : "Check in"}
        </Button>
      </CardFooter>
    </Card>
  );
}
