"use client";

import * as React from "react";
import { useMutation } from "@tanstack/react-query";
import { Button } from "@/components/ui/button";
import { parseError } from "@/lib/api";
import { changeStepIn } from "@/lib/api/talks";
import type { StepInChoice, StepInView } from "@/lib/api/types";
import { TickBox } from "./recording-agreement";
import { SettingRow } from "./setup/setting-row";

/**
 * "When may Diadi step in without being asked?" Each of the two people answers
 * on their own page, and Diadi uses only what both ticked (core/step_in.py).
 * Neither sees the other's answer, only what both picked.
 */

export const STEP_IN_QUESTION = "When may Diadi step in without being asked?";

export const STEP_IN_OPTIONS: { id: StepInChoice; label: string; said: string }[] = [
  { id: "insults", label: "If it gets insulting", said: "if it gets insulting" },
  { id: "time", label: "When five minutes are left", said: "when five minutes are left" },
  { id: "silence", label: "After a long silence", said: "after a long silence" },
  {
    id: "balance",
    label: "If one of us is doing most of the talking",
    said: "if one of you does most of the talking",
  },
  { id: "drift", label: "If we drift from what we came to talk about", said: "if you drift" },
  {
    id: "lead",
    label: "To open the call by asking each of us a question",
    said: "to open the call with a question for each of you",
  },
];

/** Ticked to start with; the rest stay off until both tick them. */
export const DEFAULT_STEP_IN: StepInChoice[] = ["insults", "time"];

/** The choices in the order the page shows them. */
function inOrder(choices: StepInChoice[]): StepInChoice[] {
  return STEP_IN_OPTIONS.map((o) => o.id).filter((id) => choices.includes(id));
}

/** A short line for what's ticked, for a folded row. */
export function stepInText(choices: StepInChoice[]): string {
  const ticked = inOrder(choices);
  if (ticked.length === 0) return "Only when we call on it";
  const first = STEP_IN_OPTIONS.find((o) => o.id === ticked[0])?.label ?? "";
  return ticked.length === 1 ? first : `${first}, and ${ticked.length - 1} more`;
}

/** What both picked, as one sentence. */
export function agreedText(agreed: StepInChoice[]): string {
  const said = inOrder(agreed).map((id) => STEP_IN_OPTIONS.find((o) => o.id === id)!.said);
  if (said.length === 0) return "Diadi stays quiet unless one of you calls on it.";
  const joined =
    said.length === 1 ? said[0] : `${said.slice(0, -1).join(", ")} and ${said[said.length - 1]}`;
  return `You both said Diadi may step in ${joined}. Otherwise it stays quiet.`;
}

/** The tick boxes, and what is always true whatever is ticked. */
export function StepInFields({
  value,
  onChange,
  disabled,
}: {
  value: StepInChoice[];
  onChange: (value: StepInChoice[]) => void;
  disabled?: boolean;
}) {
  return (
    <div className="space-y-3" data-testid="step-in-choice">
      {STEP_IN_OPTIONS.map((option) => (
        <TickBox
          key={option.id}
          checked={value.includes(option.id)}
          disabled={disabled}
          onChange={(checked) =>
            onChange(
              inOrder(
                checked ? [...value, option.id] : value.filter((id) => id !== option.id),
              ),
            )
          }
        >
          {option.label}
        </TickBox>
      ))}
      <p className="text-sm text-muted-foreground">
        It uses only what you both tick, and neither of you sees the other&apos;s answer. It always
        answers when you say &ldquo;Diadi&rdquo;. If anyone mentions violence, abuse or self-harm,
        it always stops and says so.
      </p>
    </div>
  );
}

/**
 * Before the call: what you both picked, and your own answer to change. For
 * the person who set the call up on call prep, and for the invited person on
 * their invite page (with their invite token).
 */
export function StepInCard({
  talkId,
  view,
  inviteToken,
  partnerName,
  onChanged,
}: {
  talkId: string;
  view: StepInView;
  inviteToken?: string;
  partnerName: string;
  onChanged: () => void;
}) {
  const mine = view.mine ?? DEFAULT_STEP_IN;
  const [open, setOpen] = React.useState(false);
  const [draft, setDraft] = React.useState<StepInChoice[]>(mine);
  const save = useMutation({
    mutationFn: () => changeStepIn(talkId, draft, inviteToken),
    onSuccess: () => {
      setOpen(false);
      onChanged();
    },
    onError: onChanged,
  });
  // Saving when you haven't answered is an answer, even with the boxes as they start.
  const changed = view.mine === null || inOrder(draft).join() !== inOrder(mine).join();
  // No answer is never shown as the defaults: until both answer, nothing is agreed.
  const yours =
    view.mine === null
      ? "You haven't answered yet"
      : `Your answer: ${stepInText(mine)}. Waiting for ${partnerName}`;

  return (
    <section
      aria-label="When Diadi may step in"
      className="rounded-[2rem] bg-card py-2 shadow-card"
      data-testid="step-in-card"
    >
      <SettingRow
        label="When Diadi may step in"
        value={
          view.both_answered
            ? agreedText(view.agreed)
            : `${yours}. Until you both answer, Diadi stays quiet unless called on.`
        }
        open={open}
        onToggle={() => {
          setDraft(mine);
          save.reset();
          setOpen(!open);
        }}
      >
        <p className="mb-3 text-sm font-medium">{STEP_IN_QUESTION}</p>
        <StepInFields value={draft} onChange={setDraft} disabled={save.isPending} />
        <Button
          type="button"
          variant="outline"
          className="mt-3"
          disabled={!changed || save.isPending}
          onClick={() => save.mutate()}
        >
          Save
        </Button>
        {save.isError && (
          <p role="alert" className="mt-2 text-sm text-status-error">
            {parseError(save.error).message}
          </p>
        )}
      </SettingRow>
    </section>
  );
}
