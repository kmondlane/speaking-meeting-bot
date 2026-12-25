"use client";

import * as React from "react";
import { useQuery, useQueryClient, type QueryClient } from "@tanstack/react-query";
import { getPeopleChanges } from "@/lib/api";

/** How often to ask whether anything changed, while the page is showing. */
export const PEOPLE_CHANGES_EVERY_MS = 15_000;

/**
 * Everything a status, its reason, the wreath, the lines on People, Home's graph and Coming
 * up rest on. All of it is fetched again together, so no screen keeps a
 * status another one has moved on from. ["partners"] covers the list and
 * each person's page (["partners", id]); ["goals"] the goals on each
 * person's page and on Goals, kept, put away or proposed after a read.
 */
export const STATUS_QUERIES: readonly (readonly string[])[] = [
  ["partners"],
  ["partner"],
  ["chat-glances"],
  ["analysis"],
  ["journey"],
  ["coming-up"],
  ["activity"],
  ["occasions"],
  ["chat-shared"],
  ["goals"],
  ["write-context"],
  ["write-ideas"],
];

export function refreshStatuses(queryClient: QueryClient): Promise<void> {
  return Promise.all(
    STATUS_QUERIES.map((queryKey) => queryClient.invalidateQueries({ queryKey: [...queryKey] })),
  ).then(() => undefined);
}

/**
 * Keeps every screen's statuses current without a reload. Live sync keeps
 * new WhatsApp messages and reads the chat again by itself; this asks the
 * server for a short mark (GET /people/changes) every few seconds and, when
 * it moved, fetches the statuses again. The mark costs no read of any chat:
 * the server only looks at what changed.
 */
export function usePeopleChanges(enabled = true): void {
  const queryClient = useQueryClient();
  const { data } = useQuery({
    queryKey: ["people-changes"],
    queryFn: getPeopleChanges,
    enabled,
    retry: false,
    staleTime: 0,
    refetchInterval: PEOPLE_CHANGES_EVERY_MS,
    // Coming back to the tab is when someone looks: check at once.
    refetchOnWindowFocus: true,
  });
  const last = React.useRef<string | null>(null);
  const stamp = data?.stamp ?? null;
  React.useEffect(() => {
    if (stamp === null) return;
    // The first mark is what the screens just fetched: nothing to do.
    if (last.current !== null && last.current !== stamp) {
      void refreshStatuses(queryClient);
    }
    last.current = stamp;
  }, [stamp, queryClient]);
}
