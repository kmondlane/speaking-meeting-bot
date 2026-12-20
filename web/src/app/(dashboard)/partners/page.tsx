"use client";

import * as React from "react";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { ChevronRight, Plus, Users } from "lucide-react";
import { Card, CardContent } from "@/components/ui/card";
import { EmptyState } from "@/components/common";
import { AccountAvatar } from "@/components/account";
import { InlineErrorFallback } from "@/components/error";
import { HealthBadge, PartnerAvatar } from "@/components/partners";
import {
  matches,
  PeopleHealth,
  STATUS_WORDS,
  type PeopleFilter,
} from "@/components/partners/people-health";
import { listPartners, parseError, shouldRetryQuery } from "@/lib/api";

function formatDate(iso?: string | null): string {
  if (!iso) return "";
  return new Date(iso).toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" });
}

const EVERYONE: PeopleFilter = { circle: null, status: null };

/** What the list is showing: "Your people", "Family", "Family: strained". */
function listTitle({ circle, status }: PeopleFilter): string {
  if (circle && status) return `${circle}: ${STATUS_WORDS[status].toLowerCase()}`;
  return circle ?? (status ? STATUS_WORDS[status] : "Your people");
}

/**
 * PartnersPage shows how things are with everyone at a glance, then lists
 * them: everyone you've had a talk with or added yourself, each with how the
 * two of you are doing as a status (not a score) and its trend. Picking a
 * circle or a status above narrows the list.
 */
export default function PartnersPage() {
  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ["partners"],
    queryFn: listPartners,
    retry: (failureCount, err) => shouldRetryQuery(failureCount, err, 2),
  });
  const [filter, setFilter] = React.useState<PeopleFilter>(EVERYONE);
  const partners = data?.partners ?? [];
  const shown = partners.filter((partner) => matches(partner, filter));
  const narrowed = filter.circle !== null || filter.status !== null;

  return (
    <div className="page page-wide space-y-6">
      <header>
        <div className="flex items-center justify-between gap-3">
          <h1 className="font-serif text-3xl font-semibold md:text-4xl">People</h1>
          <AccountAvatar />
        </div>
        <p className="mt-2 max-w-prose text-muted-foreground">
          How things stand with each person, from your messages and your calls. Only you see
          it.
        </p>
      </header>

      {data && partners.length === 0 && (
        <EmptyState
          icon={<Users className="h-10 w-10" aria-hidden="true" />}
          title="Nobody here yet"
          description="Add the people who matter to you: a partner, family, friends, people you work with. Each gets a page of their own, with how things stand and what to say next."
          action={{ label: "Add someone", href: "/partners/new" }}
        />
      )}

      {partners.length > 0 && (
        <PeopleHealth partners={partners} filter={filter} onFilter={setFilter} />
      )}

      {!(data && partners.length === 0) && (
        <section aria-labelledby="people-list-title" className="space-y-4">
          <div className="flex items-start justify-between gap-3">
            <div className="min-w-0 pt-2">
              <h2
                id="people-list-title"
                className="font-serif text-xl font-semibold leading-tight md:text-2xl"
              >
                {listTitle(filter)}
              </h2>
              {narrowed && (
                <button
                  type="button"
                  onClick={() => setFilter(EVERYONE)}
                  className="inline-flex min-h-11 items-center rounded text-sm font-semibold text-secondary underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                >
                  Show everyone
                </button>
              )}
              <p className="sr-only" role="status">
                {narrowed ? `${shown.length} of ${partners.length} people shown` : ""}
              </p>
            </div>
            <Link
              href="/partners/new"
              className="inline-flex min-h-11 shrink-0 items-center justify-center gap-1.5 rounded-full bg-primary px-4 text-sm font-semibold text-primary-foreground shadow-card transition-colors hover:bg-secondary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2"
            >
              <Plus className="h-4 w-4" aria-hidden="true" />
              Add someone
            </Link>
          </div>
          {isLoading && (
            <div className="space-y-3" aria-busy="true">
              {[0, 1, 2].map((i) => (
                <div key={i} className="h-20 rounded-card bg-muted animate-pulse" />
              ))}
            </div>
          )}

          {error && (
            <InlineErrorFallback message={parseError(error).message} onRetry={() => refetch()} />
          )}
          {narrowed && shown.length === 0 && (
            <p className="text-sm text-muted-foreground">No one here right now.</p>
          )}
          {shown.length > 0 && (
            <ul className="grid grid-cols-1 gap-3 lg:grid-cols-2 lg:gap-4">
              {shown.map((partner) => (
                <li key={partner.id}>
                  <Link
                    href={`/partners/${partner.id}`}
                    className="block h-full rounded-card focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                  >
                    <Card className="h-full hover:bg-muted/40 transition-colors">
                      <CardContent className="flex items-center gap-4 py-4">
                        <PartnerAvatar
                          partnerId={partner.id}
                          name={partner.name}
                          hasPhoto={partner.has_photo}
                        />
                        <div className="min-w-0 flex-1 space-y-1">
                          <div className="flex flex-wrap items-center gap-2">
                            <span className="font-medium">{partner.name}</span>
                            <HealthBadge health={partner.health} />
                            {partner.unread_follow_ups > 0 && (
                              <span className="rounded-full bg-primary px-2 py-0.5 text-xs text-primary-foreground">
                                {partner.unread_follow_ups} new {partner.unread_follow_ups === 1 ? "note" : "notes"}
                              </span>
                            )}
                          </div>
                          <p className="text-sm text-muted-foreground truncate">
                            {partner.relationship_context || partner.tags.join(" · ")}
                          </p>
                          {partner.talk_count > 0 && (
                            <p className="text-xs text-muted-foreground">
                              {partner.talk_count} {partner.talk_count === 1 ? "call" : "calls"}
                              {partner.last_talk_at ? ` · last on ${formatDate(partner.last_talk_at)}` : ""}
                            </p>
                          )}
                        </div>
                        <ChevronRight className="h-5 w-5 text-muted-foreground" aria-hidden="true" />
                      </CardContent>
                    </Card>
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </section>
      )}
    </div>
  );
}
