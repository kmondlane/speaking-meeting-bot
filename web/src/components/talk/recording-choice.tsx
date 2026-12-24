"use client";

import * as React from "react";
import { useMutation } from "@tanstack/react-query";
import { Button } from "@/components/ui/button";
import { parseError } from "@/lib/api";
import { changeRecording } from "@/lib/api/talks";
import type { RecordingChoice } from "@/lib/api/types";
import { SettingRow } from "./setup/setting-row";

export const DEFAULT_RECORDING: RecordingChoice = { keep: "transcript", days: 30 };

const KEEP: { id: RecordingChoice["keep"]; label: string }[] = [
  { id: "transcript", label: "Transcript only" },
  { id: "sound", label: "Sound and transcript" },
  { id: "picture", label: "Picture, sound and transcript" },
];

const DAYS: { days: RecordingChoice["days"]; label: string }[] = [
  { days: 7, label: "7 days" },
  { days: 30, label: "30 days" },
  { days: 90, label: "90 days" },
  { days: null, label: "Until I delete it" },
];

export function recordingChoiceText({ keep, days }: RecordingChoice): string {
  const what = KEEP.find((k) => k.id === keep)?.label ?? "";
  return days ? `${what}, for ${days} days` : `${what}, until you delete it`;
}

const CHIP = "gap-2 px-4 text-sm font-semibold normal-case tracking-normal";

/** What a call keeps, and for how long. */
export function RecordingChoiceFields({
  value,
  onChange,
}: {
  value: RecordingChoice;
  onChange: (value: RecordingChoice) => void;
}) {
  const id = React.useId();
  return (
    <>
      <div className="flex flex-wrap gap-2" role="group" aria-label="What's kept">
        {KEEP.map((item) => (
          <Button
            key={item.id}
            type="button"
            variant={value.keep === item.id ? "default" : "outline"}
            aria-pressed={value.keep === item.id}
            onClick={() => onChange({ ...value, keep: item.id })}
            className={CHIP}
          >
            {item.label}
          </Button>
        ))}
      </div>
      <p id={`${id}-for`} className="mb-2 mt-5 text-sm font-medium">
        For
      </p>
      <div className="flex flex-wrap gap-2" role="group" aria-labelledby={`${id}-for`}>
        {DAYS.map((item) => (
          <Button
            key={item.label}
            type="button"
            variant={value.days === item.days ? "default" : "outline"}
            aria-pressed={value.days === item.days}
            onClick={() => onChange({ ...value, days: item.days })}
            className={CHIP}
          >
            {item.label}
          </Button>
        ))}
      </div>
    </>
  );
}

/** On call prep: the creator changes what's kept, until the call starts. */
export function RecordingChoiceCard({
  talkId,
  value,
  partnerName,
  onChanged,
}: {
  talkId: string;
  value: RecordingChoice;
  partnerName: string;
  onChanged: () => void;
}) {
  const [open, setOpen] = React.useState(false);
  const [draft, setDraft] = React.useState(value);
  const save = useMutation({
    mutationFn: () => changeRecording(talkId, draft),
    onSuccess: () => {
      setOpen(false);
      onChanged();
    },
    onError: onChanged,
  });
  const changed = draft.keep !== value.keep || draft.days !== value.days;

  return (
    <section aria-label="What this call keeps" className="rounded-[2rem] bg-card py-2 shadow-card">
      <SettingRow
        label="What's kept"
        value={recordingChoiceText(value)}
        open={open}
        onToggle={() => {
          setDraft(value);
          save.reset();
          setOpen(!open);
        }}
      >
        <RecordingChoiceFields value={draft} onChange={setDraft} />
        <p className="mt-4 text-sm text-muted-foreground">
          If you change this, you and {partnerName} are both asked to agree again before the call can
          start.
        </p>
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
