"use client";

import * as React from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CalendarDays } from "lucide-react";
import { EmptyState } from "@/components/common";
import { InlineErrorFallback } from "@/components/error";
import { listComingUp, markInsightSeen, parseError } from "@/lib/api";
import type { ComingUp, ComingUpItem } from "@/lib/api/types";
import { ComingUpCard } from "./item";
import { inOrder } from "./order";

const KEY = ["coming-up"];

/**
 * Coming up, on Home: one list of what needs your attention across everyone,
 * soonest first, each item leading to Write or Call for that person. Dates
 * from Keep in mind, planned calls, people it's been quiet with for longer
 * than is usual for the two of you, open threads and new insights
 * (core/coming_up.py). Only you see it. `shownAbove` is a call that already
 * has its own card above the list, so while it is live it isn't said twice.
 */
export function ComingUpList({ shownAbove }: { shownAbove?: string }) {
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
    const items = (data?.items ?? []).filter(
      (item) => !(item.stage === "live" && item.open_path === `/talks/${shownAbove}`),
    );
    return { now: at, sections: inOrder(items, at) };
  }, [data, dataUpdatedAt, shownAbove]);

  return (
    <div>
      {isLoading && (
        <div className="space-y-4" aria-busy="true">
          {[0, 1, 2].map((i) => (
            <div key={i} className="h-28 animate-pulse rounded-[24px] bg-muted" />
          ))}
        </div>
      )}
      {error && !data && (
        <InlineErrorFallback message={parseError(error).message} onRetry={() => refetch()} />
      )}

      {/* On a laptop the headings stand beside the list, so it stays one column. */}
      <div className="space-y-10">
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
