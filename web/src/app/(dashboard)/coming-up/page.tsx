"use client";

import * as React from "react";
import Link from "next/link";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CalendarDays, Lock, Plus } from "lucide-react";
import { AccountAvatar } from "@/components/account";
import { EmptyState } from "@/components/common";
import { ComingUpCard } from "@/components/coming-up/item";
import { inOrder } from "@/components/coming-up/order";
import { InlineErrorFallback } from "@/components/error";
import { listComingUp, markInsightSeen, parseError } from "@/lib/api";
import type { ComingUp, ComingUpItem } from "@/lib/api/types";

const KEY = ["coming-up"];

/**
 * Coming up: one list of what needs your attention across everyone, soonest
 * first, each item leading to Write or Call for that person. Dates from Keep
 * in mind, planned calls, people it's been quiet with for longer than is
 * usual for the two of you, open threads and new insights (core/coming_up.py).
 * Only you see it. It replaced Events, which showed planned calls alone.
 */
export default function ComingUpPage() {
  const queryClient = useQueryClient();
  const { data, isLoading, error, refetch, dataUpdatedAt } = useQuery({
    queryKey: KEY,
    queryFn: listComingUp,
    // You come back here after answering someone: look again each time.
    refetchOnMount: "always",
    refetchInterval: 60_000,
  });
  const seen = useMutation({
    mutationFn: (item: ComingUpItem) => markInsightSeen(item.partner_id, item.id),
    onMutate: (item) =>
      queryClient.setQueryData<ComingUp>(KEY, (old) =>
        old && { items: old.items.filter((other) => other !== item) },
      ),
    onSettled: () => queryClient.invalidateQueries({ queryKey: KEY }),
  });
  const { sections, now } = React.useMemo(() => {
    // As of the latest answer, so the day turns over on a page left open.
    const at = dataUpdatedAt ? new Date(dataUpdatedAt) : new Date();
    return { now: at, sections: inOrder(data?.items ?? [], at) };
  }, [data, dataUpdatedAt]);

  return (
    <div className="page page-wide">
      <header className="flex items-center gap-3">
        <h1 className="mr-auto font-serif text-4xl font-bold">Coming up</h1>
        <Link
          href="/events/new"
          aria-label="Schedule a call"
          className="flex h-12 w-12 items-center justify-center rounded-full bg-card shadow-sm transition-colors hover:bg-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          <Plus className="h-6 w-6" aria-hidden="true" />
        </Link>
        <AccountAvatar />
      </header>
      <p className="mt-2 flex items-start gap-1.5 text-sm text-muted-foreground">
        <Lock className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
        What needs you, across everyone. Only you see this.
      </p>

      {isLoading && (
        <div className="mt-8 space-y-4" aria-busy="true">
          {[0, 1, 2].map((i) => (
            <div key={i} className="h-28 animate-pulse rounded-[24px] bg-muted" />
          ))}
        </div>
      )}
      {error && !data && (
        <div className="mt-8">
          <InlineErrorFallback message={parseError(error).message} onRetry={() => refetch()} />
        </div>
      )}

      {/* On a laptop the headings stand beside the list, so it stays one column. */}
      <div className="mt-8 space-y-10">
        {sections.map((section) => (
          <section
            key={section.title}
            aria-label={section.title}
            className="lg:grid lg:grid-cols-[13rem_minmax(0,1fr)] lg:gap-x-6"
          >
            <h2 className="mb-4 font-serif text-2xl font-semibold lg:sticky lg:top-10 lg:mb-0 lg:self-start lg:pt-5">
              {section.title}
            </h2>
            <ul className="space-y-4">
              {section.items.map((placed) => (
                <li key={`${placed.item.partner_id}:${placed.item.id}`}>
                  <ComingUpCard
                    placed={placed}
                    now={now}
                    onSeen={placed.item.type === "insight" ? () => seen.mutate(placed.item) : undefined}
                  />
                </li>
              ))}
            </ul>
          </section>
        ))}
      </div>

      {data && sections.length === 0 && (
        <EmptyState
          icon={<CalendarDays className="h-8 w-8" aria-hidden="true" />}
          title="Nothing needs you right now"
          description="Planned calls, birthdays and plans, messages to answer and people it's been quiet with show up here."
          action={{ label: "Write to someone", href: "/write" }}
        />
      )}
    </div>
  );
}
