"use client";

import * as React from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Pencil } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { parseError, renamePartner } from "@/lib/api";
import type { PartnerDetail } from "@/lib/api/types";

/**
 * Someone's name at the top of their page, yours to change. The new name
 * shows wherever you see them, only to you, and WhatsApp never writes over it.
 */
export function PartnerName({ partner }: { partner: PartnerDetail }) {
  const queryClient = useQueryClient();
  const [editing, setEditing] = React.useState(false);
  const [name, setName] = React.useState(partner.name);
  const pencil = React.useRef<HTMLButtonElement>(null);
  const wasEditing = React.useRef(false);
  const save = useMutation({
    mutationFn: (next: string) => renamePartner(partner.id, { name: next }),
    onSuccess: (saved) => {
      queryClient.setQueryData(["partners", partner.id], saved);
      setEditing(false);
      // Almost every screen names people, so all of them ask again.
      void queryClient.invalidateQueries();
    },
  });

  // Back to the pencil when the form closes, so the keyboard keeps its place.
  React.useEffect(() => {
    if (wasEditing.current && !editing) pencil.current?.focus();
    wasEditing.current = editing;
  }, [editing]);

  if (editing) {
    const next = name.trim();
    return (
      <form
        className="mt-3 w-full max-w-sm space-y-3"
        aria-label={`Change ${partner.name}'s name`}
        onSubmit={(event) => {
          event.preventDefault();
          if (next === partner.name) setEditing(false);
          else if (next) save.mutate(next);
        }}
        onKeyDown={(event) => {
          if (event.key === "Escape" && !save.isPending) setEditing(false);
        }}
      >
        <h1 className="sr-only">{partner.name}</h1>
        <label htmlFor="partner-name" className="sr-only">
          Name
        </label>
        <Input
          id="partner-name"
          value={name}
          onChange={(event) => setName(event.target.value)}
          maxLength={80}
          autoFocus
          autoComplete="off"
          className="text-center"
        />
        {save.error && (
          <p role="alert" className="text-sm text-destructive">
            {parseError(save.error).message}
          </p>
        )}
        <div className="flex items-center justify-center gap-2">
          <Button type="submit" size="sm" disabled={save.isPending || !next}>
            {save.isPending ? "Saving…" : "Save"}
          </Button>
          <Button
            type="button"
            size="sm"
            variant="ghost"
            disabled={save.isPending}
            onClick={() => setEditing(false)}
          >
            Cancel
          </Button>
        </div>
        <p className="text-xs text-muted-foreground">Only you see this name.</p>
      </form>
    );
  }

  return (
    <div className="mt-3 flex max-w-full items-center justify-center gap-1">
      <h1 className="min-w-0 break-words font-serif text-3xl font-semibold">{partner.name}</h1>
      {/* Someone known only from calls isn't one of your saved people. */}
      {partner.source !== "talk" && (
        <Button
          ref={pencil}
          type="button"
          size="icon"
          variant="ghost"
          aria-label={`Change ${partner.name}'s name`}
          className="h-11 w-11 shrink-0 text-muted-foreground"
          onClick={() => {
            setName(partner.name);
            save.reset();
            setEditing(true);
          }}
        >
          <Pencil className="h-4 w-4" aria-hidden="true" />
        </Button>
      )}
    </div>
  );
}
