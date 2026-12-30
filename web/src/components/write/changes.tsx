"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Trash2 } from "lucide-react";
import { Fold } from "@/components/ui/fold";
import { TEXT_ACTION } from "@/components/write/styles";
import { deleteChanges, getChanges, keepChange, parseError } from "@/lib/api";
import type { DraftChange } from "@/lib/api/types";

const changesKey = (partnerId: string) => ["write-changes", partnerId];

/** A message as Diadi put it in the box. For one suggested by a read of the
 * chat, which model made that read. */
export interface Wrote {
  text: string;
  readBy?: string | null;
}

export function isGemma(model: string): boolean {
  return /gemma/i.test(model);
}

/** "google.gemma-4-31b" as a person would say it. */
export function modelName(model: string): string {
  return isGemma(model) ? "Gemma" : model.replace(/^gpt/, "GPT");
}

/** Keeps a message Diadi wrote beside what left the box. Only while this
 * person is one of those chosen to try another model with. */
export function useKeepChange(partnerId: string, trying: boolean) {
  const queryClient = useQueryClient();
  return (wrote: Wrote | null, used: string, how: DraftChange["how"]) => {
    if (!trying || !wrote?.text.trim() || !used.trim()) return;
    keepChange(partnerId, { wrote: wrote.text, used, how, read_by: wrote.readBy ?? null })
      .then(() => queryClient.invalidateQueries({ queryKey: changesKey(partnerId) }))
      // The message is on its way either way.
      .catch(() => undefined);
  };
}

/** What Diadi wrote to someone beside what you made of it, the latest first. */
export function Changes({ partnerId, trying }: { partnerId: string; trying: boolean }) {
  const queryClient = useQueryClient();
  const changes = useQuery({
    queryKey: changesKey(partnerId),
    queryFn: () => getChanges(partnerId),
    enabled: trying,
    retry: false,
  }).data?.changes;
  const remove = useMutation({
    mutationFn: () => deleteChanges(partnerId),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: changesKey(partnerId) }),
  });
  if (!trying || !changes?.length) return null;
  const changed = changes.filter((change) => change.wrote !== change.used).length;
  return (
    <Fold
      headingId="changes-title"
      title="What you changed"
      summary={`${changed} of ${changes.length} ${changes.length === 1 ? "message" : "messages"}`}
    >
      <ul className="space-y-3" data-testid="write-changes">
        {changes.map((change) => (
          <li key={change.id} className="rounded-2xl border border-border/60 bg-card p-4">
            <p className="text-xs font-semibold text-muted-foreground">
              {modelName(change.model)} wrote
            </p>
            <p className="mt-1 whitespace-pre-wrap font-serif text-base leading-snug [overflow-wrap:anywhere]">
              {change.wrote}
            </p>
            <p className="mt-3 text-xs font-semibold text-muted-foreground">
              {change.wrote === change.used
                ? "You changed nothing"
                : change.how === "copied"
                  ? "You copied"
                  : "You opened in WhatsApp"}
            </p>
            {change.wrote !== change.used && (
              <p className="mt-1 whitespace-pre-wrap font-serif text-base leading-snug [overflow-wrap:anywhere]">
                {change.used}
              </p>
            )}
          </li>
        ))}
      </ul>
      <button
        type="button"
        disabled={remove.isPending}
        onClick={() => remove.mutate()}
        className={`${TEXT_ACTION} mt-2 text-sm`}
      >
        <Trash2 className="h-4 w-4" aria-hidden="true" />
        Delete these
      </button>
      {remove.isError && (
        <p role="alert" className="text-sm text-destructive">
          {parseError(remove.error).message}
        </p>
      )}
    </Fold>
  );
}
