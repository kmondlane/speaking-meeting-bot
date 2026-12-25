"use client";

import * as React from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, CalendarDays } from "lucide-react";
import { EmptyState } from "@/components/common";
import { InlineErrorFallback } from "@/components/error";
import { SearchBar } from "@/components/hub";
import { PersonRow } from "@/components/occasions/person-row";
import { Sprig } from "@/components/occasions/sprig";
import { CIRCLES, circlesOf } from "@/components/partners/people-health";
import { Button } from "@/components/ui/button";
import { Fold } from "@/components/ui/fold";
import { OUTLINE_ACTION } from "@/components/write/styles";
import { ApiError, getOccasion, markForOccasion, parseError, shouldRetryQuery } from "@/lib/api";
import type { OccasionMark, OccasionPage, OccasionPerson } from "@/lib/api/types";
import { cn } from "@/lib/utils";

/** Which part of the page someone is in. */
type Place = "waiting" | "rest" | "said" | "skipped";

function placeFor(person: OccasionPerson): Place {
  if (person.skipped) return "skipped";
  if (person.said) return "said";
  return person.waiting ? "waiting" : "rest";
}

function withMark(person: OccasionPerson, mark: OccasionMark): OccasionPerson {
  const said = mark === "said";
  return {
    ...person,
    said,
    said_by: said ? "you" : null,
    said_at: null,
    skipped: mark === "skipped",
    waiting: person.waiting && mark === "not_said",
  };
}

/**
 * A holiday's page: everyone you added, who you have wished well, who wished
 * you, and a message to write to each (core/occasions.py). Your greetings on
 * WhatsApp tick themselves; the others you tick. Everyone stays where they
 * were when you came, so nobody moves as you reach for them.
 */
export default function OccasionPageView() {
  const { id } = useParams<{ id: string }>();
  const queryClient = useQueryClient();
  const key = ["occasions", id];
  const { data, isLoading, error, refetch, isFetchedAfterMount } = useQuery({
    queryKey: key,
    queryFn: () => getOccasion(id),
    refetchOnMount: "always",
    retry: (failureCount, err) => shouldRetryQuery(failureCount, err, 2),
  });
  const mark = useMutation({
    mutationFn: ({ person, as }: { person: OccasionPerson; as: OccasionMark }) =>
      markForOccasion(id, person.partner_id, as),
    onMutate: async ({ person, as }) => {
      await queryClient.cancelQueries({ queryKey: ["occasions"] });
      queryClient.setQueryData<OccasionPage>(
        key,
        (old) =>
          old && {
            ...old,
            people: old.people.map((p) => (p.partner_id === person.partner_id ? withMark(p, as) : p)),
          },
      );
    },
    onSettled: () => queryClient.invalidateQueries({ queryKey: ["occasions"] }),
  });
  const marking = mark.isPending;
  const [writing, setWriting] = React.useState<string | null>(null);
  const [search, setSearch] = React.useState("");
  const [circle, setCircle] = React.useState<string | null>(null);
  const [places, setPlaces] = React.useState<Record<string, Place>>({});
  React.useEffect(() => {
    // An answer kept from an earlier visit is out of date: wait for a new one
    // (a mark made meanwhile changes the kept one, and counts as an answer).
    if (!data || !isFetchedAfterMount || marking) return;
    setPlaces((old) => {
      const fresh = data.people.filter((person) => !(person.partner_id in old));
      if (fresh.length === 0) return old;
      return { ...old, ...Object.fromEntries(fresh.map((p) => [p.partner_id, placeFor(p)])) };
    });
  }, [data, isFetchedAfterMount, marking]);

  const people = data?.people ?? [];
  const circles = CIRCLES.filter((name) => people.some((p) => circlesOf(p).includes(name)));
  const words = search.trim().toLowerCase();
  const shown = people.filter(
    (person) =>
      (!circle || circlesOf(person).includes(circle)) &&
      (!words || person.name.toLowerCase().includes(words)),
  );
  const inPlace = (place: Place) =>
    shown.filter((person) => (places[person.partner_id] ?? placeFor(person)) === place);
  const [waiting, rest, said, skipped] = (["waiting", "rest", "said", "skipped"] as const).map(inPlace) as [
    OccasionPerson[],
    OccasionPerson[],
    OccasionPerson[],
    OccasionPerson[],
  ];
  const wished = people.filter((person) => person.said).length;
  const count = people.filter((person) => !person.skipped).length;

  const list = (members: OccasionPerson[], label: string) =>
    data && (
      <ul className="space-y-3" aria-label={label}>
        {members.map((person) => (
          <PersonRow
            key={person.partner_id}
            occasion={data}
            person={person}
            writing={writing === person.partner_id}
            onWriting={(on) => setWriting(on ? person.partner_id : null)}
            onMark={(as) => {
              if (writing === person.partner_id) setWriting(null);
              mark.mutate({ person, as });
            }}
          />
        ))}
      </ul>
    );

  const closed = error instanceof ApiError && error.status === 404;
  return (
    <div className="page page-default space-y-6">
      <Button asChild variant="ghost" size="sm" className="md:min-h-11">
        <Link href="/hub">
          <ArrowLeft className="mr-1 h-4 w-4" aria-hidden="true" />
          Home
        </Link>
      </Button>

      {isLoading && (
        <div className="space-y-3" aria-busy="true">
          {[0, 1, 2, 3].map((i) => (
            <div key={i} className="h-20 animate-pulse rounded-[24px] bg-muted motion-reduce:animate-none" />
          ))}
        </div>
      )}
      {closed && (
        <EmptyState
          icon={<CalendarDays className="h-8 w-8" aria-hidden="true" />}
          title="This holiday is over"
          action={{ label: "Home", href: "/hub" }}
        />
      )}
      {error && !closed && !data && (
        <InlineErrorFallback message={parseError(error).message} onRetry={() => refetch()} />
      )}

      {data && !closed && (
        <>
          <header className="flex items-center gap-4 rounded-[24px] bg-gradient-to-br from-[#4B7059] to-[#3D5C4A] p-5 text-white shadow-card md:p-7">
            <Sprig occasionId={data.id} className="h-14 w-auto shrink-0 md:h-16" />
            <div className="min-w-0">
              <h1 className="font-serif text-3xl font-semibold leading-tight md:text-4xl">{data.name}</h1>
              <p className="mt-1 text-sm" aria-live="polite" data-testid="holiday-progress">
                {wished} of {count} wished {data.wish}
              </p>
            </div>
          </header>
          <p className="text-xs text-muted-foreground">
            Only you see this. Diadi never sends anything: you do, from your own WhatsApp.
          </p>
          {mark.isError && (
            <p role="alert" className="text-sm text-destructive">
              {parseError(mark.error).message}
            </p>
          )}

          {people.length === 0 ? (
            <EmptyState title="Nobody here yet" action={{ label: "Add someone", href: "/partners/new" }} />
          ) : (
            <>
              {people.length > 5 && (
                <SearchBar value={search} onChange={setSearch} placeholder="Search people" />
              )}
              {circles.length > 1 && (
                <div role="group" aria-label="Show" className="flex flex-wrap gap-2">
                  {[null, ...circles].map((name) => (
                    <button
                      key={name ?? "all"}
                      type="button"
                      aria-pressed={circle === name}
                      onClick={() => setCircle(name)}
                      className={cn(
                        OUTLINE_ACTION,
                        "aria-pressed:border-primary aria-pressed:bg-primary/10",
                      )}
                    >
                      {name ?? "All"}
                    </button>
                  ))}
                </div>
              )}
              {shown.length === 0 && (
                <p className="text-sm text-muted-foreground" data-testid="no-search-results">
                  Nobody matches{words ? ` “${search.trim()}”` : ""}.
                </p>
              )}
              {waiting.length > 0 && (
                <section aria-labelledby="holiday-waiting">
                  <h2 id="holiday-waiting" className="mb-4 font-serif text-2xl font-semibold">
                    Wished you {data.wish}
                  </h2>
                  {list(waiting, `Wished you ${data.wish}`)}
                </section>
              )}
              {rest.length > 0 && (
                <section aria-labelledby="holiday-rest">
                  <h2 id="holiday-rest" className="mb-4 font-serif text-2xl font-semibold">
                    {waiting.length > 0 ? "Everyone else" : "Your people"}
                  </h2>
                  {list(rest, waiting.length > 0 ? "Everyone else" : "Your people")}
                </section>
              )}
              {said.length > 0 && (
                <Fold
                  headingId="holiday-said"
                  title="Already wished"
                  summary={said.length === 1 ? "1 person" : `${said.length} people`}
                >
                  {list(said, "Already wished")}
                </Fold>
              )}
              {skipped.length > 0 && (
                <Fold
                  headingId="holiday-skipped"
                  title="Left out"
                  summary={skipped.length === 1 ? "1 person" : `${skipped.length} people`}
                >
                  {list(skipped, "Left out")}
                </Fold>
              )}
            </>
          )}
        </>
      )}
    </div>
  );
}
