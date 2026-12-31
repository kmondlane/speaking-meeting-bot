"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Switch } from "@/components/ui/switch";
import { parseError } from "@/lib/api";
import { getWeeklyNote, setWeeklyNote } from "@/lib/api/weekly-note";

/** The opt-in weekly email. Shown only where the server can really send it. */
export function WeeklyNote({ email }: { email: string }) {
  const queryClient = useQueryClient();
  const note = useQuery({ queryKey: ["weekly-note"], queryFn: getWeeklyNote });
  const save = useMutation({
    mutationFn: setWeeklyNote,
    onSuccess: (saved) => queryClient.setQueryData(["weekly-note"], saved),
  });
  if (!note.data?.available) return null;
  const { on, time_zone, example } = note.data;

  return (
    <section aria-label="Weekly note" className="rounded-3xl bg-card p-5 shadow-sm">
      <h2 className="text-xs font-bold uppercase tracking-widest text-muted-foreground">
        Weekly note
      </h2>
      <p className="mt-2 text-sm text-muted-foreground">
        An email to {email} on Monday, only when something needs you. It gives counts only,
        never who or what.
      </p>
      <div className="mt-3 flex items-center gap-3">
        <Switch
          id="weekly-note"
          checked={on}
          disabled={save.isPending}
          onCheckedChange={(checked) => save.mutate(checked)}
        />
        <label htmlFor="weekly-note" className="text-sm font-medium">
          Send me the weekly note
        </label>
      </div>
      {on && time_zone && (
        <p className="mt-2 text-sm">Sent on Mondays, usually in the morning, {time_zone.replace(/_/g, " ")} time.</p>
      )}
      {save.isError && (
        <p role="alert" className="mt-2 text-sm text-status-error">
          {parseError(save.error).message}
        </p>
      )}
      <figure className="mt-3 rounded-2xl border p-4 text-xs text-muted-foreground">
        <figcaption className="font-medium">An example</figcaption>
        <p className="mt-2 font-medium">{example.subject}</p>
        <p className="mt-2 whitespace-pre-line break-words">{example.text}</p>
      </figure>
    </section>
  );
}
