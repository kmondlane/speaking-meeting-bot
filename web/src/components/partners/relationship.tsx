"use client";

import * as React from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Check, Pencil } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { cn } from "@/lib/utils";
import { describePartner, parseError } from "@/lib/api";
import type { PartnerDetail } from "@/lib/api/types";

export const RELATIONSHIP_TAGS = ["Life Partner", "Co-Parent", "Family", "Professional", "Friend"];

/**
 * How you'd describe the bond with someone: tags and a line or two. When
 * Diadi read your chat with them it fills this in as a guess, says so, and
 * leaves it to you to keep ("Looks right") or change. Once you save, it is
 * yours and Diadi doesn't guess again. Only you see it.
 */
export function Relationship({ partner }: { partner: PartnerDetail }) {
  const queryClient = useQueryClient();
  const [editing, setEditing] = React.useState(false);
  const [context, setContext] = React.useState(partner.relationship_context);
  const [tags, setTags] = React.useState<string[]>(partner.tags);
  const save = useMutation({
    mutationFn: (body: { relationship_context: string; tags: string[] }) =>
      describePartner(partner.id, body),
    onSuccess: (saved) => {
      queryClient.setQueryData(["partners", partner.id], saved);
      void queryClient.invalidateQueries({ queryKey: ["partners"], exact: true });
      setEditing(false);
    },
  });

  // Someone known only from talks has no page of yours to write on.
  const canEdit = partner.source !== "talk";
  const empty = partner.tags.length === 0 && !partner.relationship_context;

  function open() {
    setContext(partner.relationship_context);
    setTags(partner.tags);
    save.reset();
    setEditing(true);
  }

  function toggle(tag: string) {
    setTags((now) => (now.includes(tag) ? now.filter((t) => t !== tag) : [...now, tag]));
  }

  if (editing) {
    const choices = [...RELATIONSHIP_TAGS, ...tags.filter((t) => !RELATIONSHIP_TAGS.includes(t))];
    return (
      <form
        className="w-full max-w-prose space-y-3 text-left"
        aria-label={`How you know ${partner.name}`}
        onSubmit={(event) => {
          event.preventDefault();
          save.mutate({ relationship_context: context.trim(), tags });
        }}
      >
        <div className="flex flex-wrap justify-center gap-2">
          {choices.map((tag) => {
            const on = tags.includes(tag);
            return (
              <button
                key={tag}
                type="button"
                aria-pressed={on}
                onClick={() => toggle(tag)}
                className={cn(
                  "flex min-h-11 items-center gap-1.5 rounded-full px-4 text-sm transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
                  on
                    ? "border-2 border-primary bg-primary/10 font-semibold text-primary"
                    : "border border-border bg-card font-medium text-muted-foreground hover:border-primary/40 hover:text-primary",
                )}
              >
                {tag}
                {on && <Check className="h-4 w-4" aria-hidden="true" />}
              </button>
            );
          })}
        </div>
        <label htmlFor="relationship-context" className="sr-only">
          How you know {partner.name}
        </label>
        <Textarea
          id="relationship-context"
          value={context}
          onChange={(event) => setContext(event.target.value)}
          maxLength={2000}
          rows={3}
          placeholder={`Who ${partner.name} is to you, in a line or two`}
        />
        {save.error && (
          <p role="alert" className="text-sm text-destructive">
            {parseError(save.error).message}
          </p>
        )}
        <div className="flex items-center justify-center gap-2">
          <Button type="submit" size="sm" disabled={save.isPending}>
            {save.isPending ? "Saving…" : "Save"}
          </Button>
          <Button type="button" size="sm" variant="ghost" onClick={() => setEditing(false)}>
            Cancel
          </Button>
        </div>
        <p className="text-center text-xs text-muted-foreground">Only you see this.</p>
      </form>
    );
  }

  return (
    <div className="flex flex-col items-center gap-3" data-testid="relationship">
      {partner.tags.length > 0 && (
        <ul className="flex flex-wrap justify-center gap-2" aria-label="Tags">
          {partner.tags.map((tag) => (
            <li
              key={tag}
              className="rounded-full bg-primary/10 px-3 py-1 text-xs font-semibold uppercase tracking-wide text-secondary"
            >
              {tag}
            </li>
          ))}
        </ul>
      )}
      {partner.relationship_context && (
        <p className="max-w-prose text-muted-foreground">{partner.relationship_context}</p>
      )}
      {canEdit && partner.relationship_suggested && (
        <div className="flex flex-col items-center gap-2">
          <p className="text-xs text-muted-foreground">
            Filled in from your chat for you to check. Only you see it.
          </p>
          <div className="flex items-center gap-2">
            <Button
              size="sm"
              variant="outline"
              disabled={save.isPending}
              onClick={() =>
                save.mutate({
                  relationship_context: partner.relationship_context,
                  tags: partner.tags,
                })
              }
            >
              Looks right
            </Button>
            <Button size="sm" variant="ghost" onClick={open}>
              <Pencil className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
              Edit
            </Button>
          </div>
          {save.error && (
            <p role="alert" className="text-sm text-destructive">
              {parseError(save.error).message}
            </p>
          )}
        </div>
      )}
      {canEdit && !partner.relationship_suggested && (
        <Button size="sm" variant="ghost" onClick={open} className="text-muted-foreground">
          <Pencil className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
          {empty ? `Add how you know ${partner.name}` : "Edit"}
        </Button>
      )}
    </div>
  );
}
