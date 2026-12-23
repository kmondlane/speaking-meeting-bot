"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { getPreferences, parseError, savePreferences } from "@/lib/api";
import type { Preferences } from "@/lib/api/types";
import { cn } from "@/lib/utils";

type Persona = NonNullable<Preferences["facilitator"]>;

const ROLES: { id: Persona; name: string; about: string }[] = [
  { id: "neutral_mediator", name: "Neutral", about: "Keeps things even and never takes a side." },
  { id: "deep_empath", name: "Empathetic", about: "Slows down for feelings and checks you both feel heard." },
  { id: "decision_catalyst", name: "Decisive", about: "Keeps you moving toward a decision." },
];

/** The role new calls start with. */
export function FacilitatorRole() {
  const queryClient = useQueryClient();
  const prefs = useQuery({ queryKey: ["preferences"], queryFn: getPreferences });
  const save = useMutation({
    mutationFn: (facilitator: Persona) => savePreferences({ facilitator }),
    onSuccess: (saved) => queryClient.setQueryData(["preferences"], saved),
  });
  const chosen = save.variables ?? prefs.data?.facilitator ?? null;

  return (
    <section aria-label="Calls" className="rounded-3xl bg-card p-5 shadow-sm">
      <h2 className="text-xs font-bold uppercase tracking-widest text-muted-foreground">Calls</h2>
      <p className="mt-2 text-sm text-muted-foreground">
        Diadi joins your calls as a facilitator, for the conversations that are harder to have
        on your own. This is the role new calls start with; you can still change it for each
        call.
      </p>
      <div role="radiogroup" aria-label="Facilitator" className="mt-3 space-y-2">
        {ROLES.map((role) => (
          <button
            key={role.id}
            type="button"
            role="radio"
            aria-checked={chosen === role.id}
            disabled={save.isPending || prefs.isLoading}
            onClick={() => save.mutate(role.id)}
            className={cn(
              "flex min-h-14 w-full flex-col rounded-2xl border px-4 py-3 text-left transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
              chosen === role.id ? "border-primary bg-primary/10" : "hover:bg-muted",
            )}
          >
            <span className="font-medium">{role.name}</span>
            <span className="text-xs text-muted-foreground">{role.about}</span>
          </button>
        ))}
      </div>
      <p className="mt-2 text-xs text-muted-foreground" aria-live="polite">
        {save.isError ? parseError(save.error).message : save.isSuccess ? "Saved" : ""}
      </p>
    </section>
  );
}
