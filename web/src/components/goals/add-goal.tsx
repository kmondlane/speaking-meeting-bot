"use client";

import * as React from "react";
import Link from "next/link";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Lock } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { addGoal, listPartners, parseError } from "@/lib/api";

const GOAL_MAX = 200;

/**
 * A goal of your own with someone, in your words. It is only kept: no call is
 * planned and nobody is told. From its card you can write to them about it, or
 * bring it into a call later.
 */
export function AddGoal({
  onDone,
  partner,
}: {
  onDone: () => void;
  /** On someone's page the goal is with them: there's no one to choose. */
  partner?: { id: string; name: string };
}) {
  const queryClient = useQueryClient();
  const partners = useQuery({
    queryKey: ["partners"],
    queryFn: listPartners,
    enabled: !partner,
  });
  const people = partners.data?.partners ?? [];
  const [partnerId, setPartnerId] = React.useState("");
  const [text, setText] = React.useState("");
  const id = React.useId();
  // With only one person, there's nothing to choose.
  const chosen =
    partner?.id || partnerId || (people.length === 1 ? people[0]?.id ?? "" : "");
  const add = useMutation({
    mutationFn: () => addGoal(chosen, text.trim()),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["goals"] });
      onDone();
    },
  });

  return (
    <section aria-labelledby={`${id}-heading`} className="rounded-[2rem] bg-card p-6 shadow-sm">
      <h2 id={`${id}-heading`} className="font-serif text-2xl font-semibold">
        {partner ? `Add a goal with ${partner.name}` : "Add a goal"}
      </h2>
      {!partner && partners.data && people.length === 0 ? (
        <>
          <p className="mt-2 text-sm text-muted-foreground">A goal is with someone. Add them first.</p>
          <div className="mt-4 flex flex-wrap gap-2">
            <Button asChild className="min-h-11 rounded-full">
              <Link href="/partners/new">Add someone</Link>
            </Button>
            <Button type="button" variant="ghost" className="min-h-11 rounded-full" onClick={onDone}>
              Cancel
            </Button>
          </div>
        </>
      ) : (
        <form
          className="mt-4 space-y-4"
          onSubmit={(event) => {
            event.preventDefault();
            if (chosen && text.trim() && !add.isPending) add.mutate();
          }}
        >
          {!partner && (
          <div>
            <label htmlFor={`${id}-who`} className="text-sm font-semibold">
              With
            </label>
            <select
              id={`${id}-who`}
              autoFocus
              value={chosen}
              onChange={(event) => setPartnerId(event.target.value)}
              className="mt-2 block min-h-12 w-full rounded-xl border border-input bg-background px-4 text-base focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
            >
              <option value="" disabled>
                {partners.isLoading ? "Loading…" : "Choose someone"}
              </option>
              {people.map((person) => (
                <option key={person.id} value={person.id}>
                  {person.name}
                </option>
              ))}
            </select>
          </div>
          )}
          <div>
            <label htmlFor={`${id}-goal`} className="text-sm font-semibold">
              Your goal
            </label>
            <Textarea
              id={`${id}-goal`}
              autoFocus={!!partner}
              rows={2}
              maxLength={GOAL_MAX}
              value={text}
              onChange={(event) => setText(event.target.value)}
              placeholder="Agree on a regular Sunday together"
              className="mt-2 md:text-base"
            />
          </div>
          {(add.error ?? partners.error) && (
            <p role="alert" className="text-sm text-destructive">
              {parseError(add.error ?? partners.error).message}
            </p>
          )}
          <div className="flex flex-wrap gap-2">
            <Button type="submit" className="min-h-11 rounded-full" disabled={!chosen || !text.trim() || add.isPending}>
              {add.isPending ? "Saving…" : "Save goal"}
            </Button>
            <Button type="button" variant="ghost" className="min-h-11 rounded-full" onClick={onDone}>
              Cancel
            </Button>
          </div>
        </form>
      )}
      <p className="mt-4 flex items-start gap-1.5 text-xs text-muted-foreground">
        <Lock className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
        Only you see your goal, unless you bring it into a call.
      </p>
    </section>
  );
}
