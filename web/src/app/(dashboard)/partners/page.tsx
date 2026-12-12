"use client";

import * as React from "react";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { ChevronRight, Users } from "lucide-react";
import { Card, CardContent } from "@/components/ui/card";
import { EmptyState } from "@/components/common";
import { InlineErrorFallback } from "@/components/error";
import { HealthBadge } from "@/components/partners";
import { listPartners, parseError, shouldRetryQuery } from "@/lib/api";

function formatDate(iso?: string | null): string {
  if (!iso) return "";
  return new Date(iso).toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" });
}

/**
 * PartnersPage lists everyone you've had a talk with, each with how the two
 * of you are doing as a status (not a score) and its trend.
 */
export default function PartnersPage() {
  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ["partners"],
    queryFn: listPartners,
    retry: (failureCount, err) => shouldRetryQuery(failureCount, err, 2),
  });

  return (
    <div className="p-4 md:p-8 max-w-3xl mx-auto space-y-6">
      <header>
        <h1 className="font-serif text-3xl font-semibold">Partners</h1>
        <p className="text-muted-foreground mt-1">
          How things are going with each person, from your check-ins and your talks.
        </p>
      </header>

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

      {data && data.partners.length === 0 && (
        <EmptyState
          icon={<Users className="h-10 w-10" aria-hidden="true" />}
          title="No partners yet"
          description="Once you've had a talk, the person you talked with shows up here."
          action={{ label: "Start a talk", href: "/talks/new" }}
        />
      )}

      {data && data.partners.length > 0 && (
        <ul className="space-y-3">
          {data.partners.map((partner) => (
            <li key={partner.id}>
              <Link
                href={`/partners/${partner.id}`}
                className="block rounded-card focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
              >
                <Card className="hover:bg-muted/40 transition-colors">
                  <CardContent className="flex items-center gap-4 py-4">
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
                        {partner.relationship_context}
                      </p>
                      <p className="text-xs text-muted-foreground">
                        {partner.talk_count} {partner.talk_count === 1 ? "talk" : "talks"}
                        {partner.last_talk_at ? ` · last on ${formatDate(partner.last_talk_at)}` : ""}
                      </p>
                    </div>
                    <ChevronRight className="h-5 w-5 text-muted-foreground" aria-hidden="true" />
                  </CardContent>
                </Card>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
