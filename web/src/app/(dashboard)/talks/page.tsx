"use client";

import * as React from "react";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { ArrowLeft } from "lucide-react";
import { Button } from "@/components/ui/button";
import { InlineErrorFallback } from "@/components/error";
import { RecentTalksList, SearchBar } from "@/components/hub";
import { listTalks, parseError, shouldRetryQuery } from "@/lib/api";
import { transformTalk } from "@/lib/transform-talk";

/**
 * Every call, planned and past, with a search. Home used to carry this list;
 * it is one link away now, so home stays about people.
 */
export default function CallsPage() {
  const [search, setSearch] = React.useState("");
  const { data, isLoading, error, refetch } = useQuery({
    // Its own key: home asks for the latest only, this page for every one.
    queryKey: ["talks", "all"],
    queryFn: async () => (await listTalks({ limit: 1000 })).talks.map(transformTalk),
    retry: (failureCount, err) => shouldRetryQuery(failureCount, err, 2),
  });
  const talks = data ?? [];
  const words = search.trim().toLowerCase();
  const shown = words
    ? talks.filter((talk) =>
        [talk.goal, talk.title ?? "", ...talk.participants.map((p) => p.name)].some((text) =>
          text.toLowerCase().includes(words),
        ),
      )
    : talks;
  return (
    <div className="page page-wide space-y-6">
      <Button asChild variant="ghost" size="sm" className="md:min-h-11">
        <Link href="/hub">
          <ArrowLeft className="mr-1 h-4 w-4" aria-hidden="true" />
          Home
        </Link>
      </Button>
      <h1 className="font-serif text-3xl font-semibold md:text-4xl">Your calls</h1>
      {isLoading && <div className="h-48 animate-pulse rounded-card bg-muted" aria-busy="true" />}
      {error && (
        <InlineErrorFallback message={parseError(error).message} onRetry={() => refetch()} />
      )}
      {talks.length > 1 && (
        <SearchBar value={search} onChange={setSearch} placeholder="Search calls" className="lg:max-w-xl" />
      )}
      {data &&
        (words && shown.length === 0 ? (
          <p className="text-sm text-muted-foreground" data-testid="no-search-results">
            No calls match &ldquo;{search.trim()}&rdquo;.
          </p>
        ) : (
          <RecentTalksList talks={shown} limit={10} />
        ))}
    </div>
  );
}
