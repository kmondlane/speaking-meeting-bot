"use client";

import * as React from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { ArrowLeft } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { InlineErrorFallback } from "@/components/error";
import { HealthBadge, HealthReasons, RememberToggle, WhatsAppChat } from "@/components/partners";
import { getPartner, parseError, shouldRetryQuery } from "@/lib/api";
import type { PartnerTalk } from "@/lib/api/types";

function formatDate(iso: string): string {
  return new Date(iso).toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" });
}

function talkFacts(talk: PartnerTalk): string {
  if (talk.status !== "ended") return "Not finished yet";
  const facts: string[] = [];
  facts.push(
    talk.check_ins_recorded === 2
      ? "you both checked in"
      : talk.check_ins_recorded === 1
        ? "one of you checked in"
        : "no check-ins yet",
  );
  if (talk.balance_status === "severe_imbalance") facts.push("one person did most of the talking");
  if (talk.balance_status === "balanced") facts.push("talking shared evenly");
  if (talk.escalations > 0) facts.push("Diadi stepped in to cool things down");
  if (talk.agreements != null) {
    facts.push(talk.agreements > 0 ? `${talk.agreements} agreed` : "no agreement");
  }
  if (talk.unread_follow_ups > 0) {
    facts.push(`${talk.unread_follow_ups} new ${talk.unread_follow_ups === 1 ? "note" : "notes"}`);
  }
  if (talk.open_follow_ups > 0) {
    facts.push(`${talk.open_follow_ups} open ${talk.open_follow_ups === 1 ? "follow-up" : "follow-ups"}`);
  }
  if (!talk.remembered) facts.push("not linked");
  return facts.join(" · ");
}

/**
 * PartnerPage shows how a pair is doing: the status, why, its trend, and
 * the talks it comes from.
 */
export default function PartnerPage() {
  const params = useParams<{ id: string }>();
  const partnerId = params.id;
  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ["partners", partnerId],
    queryFn: () => getPartner(partnerId),
    retry: (failureCount, err) => shouldRetryQuery(failureCount, err, 2),
  });
  const latestTalk = data?.talks.find((talk) => talk.status !== "archived");

  return (
    <div className="p-4 md:p-8 max-w-3xl mx-auto space-y-6">
      <Button asChild variant="ghost" size="sm">
        <Link href="/partners">
          <ArrowLeft className="mr-1 h-4 w-4" aria-hidden="true" />
          Partners
        </Link>
      </Button>

      {isLoading && <div className="h-48 rounded-card bg-muted animate-pulse" aria-busy="true" />}

      {error && (
        <InlineErrorFallback message={parseError(error).message} onRetry={() => refetch()} />
      )}

      {data && (
        <>
          <header className="space-y-2">
            <h1 className="font-serif text-3xl font-semibold">{data.name}</h1>
            <p className="text-muted-foreground">{data.relationship_context}</p>
          </header>

          <Card>
            <CardHeader>
              <CardTitle className="flex flex-wrap items-center gap-3 font-serif text-xl">
                How you two are doing
                <HealthBadge health={data.health} />
              </CardTitle>
              <CardDescription>
                {data.remembered_talks > 0 ? (
                  <>
                    From your last {data.health.talks_considered}{" "}
                    {data.health.talks_considered === 1 ? "linked talk" : "linked talks"}: how
                    you each felt afterwards, how evenly you shared the talking, and whether you
                    reached agreements.
                  </>
                ) : (
                  <>Diadi looks only at talks you&apos;ve both agreed it can link.</>
                )}
              </CardDescription>
            </CardHeader>
            <CardContent>
              <HealthReasons reasons={data.health.reasons} />
            </CardContent>
          </Card>

          <RememberToggle
            key={String(data.you_remember)}
            partnerId={data.id}
            partnerName={data.name}
            rememberedBy={data.you_remember ? ["creator"] : []}
          />

          {/* One WhatsApp chat per pair: the latest talk stands for it. */}
          {latestTalk && <WhatsAppChat talkId={latestTalk.id} />}

          <section className="space-y-3">
            <h2 className="font-serif text-xl font-semibold">Talks together</h2>
            <ul className="space-y-2">
              {data.talks.map((talk) => (
                <li key={talk.id}>
                  <Link
                    href={talk.open_path || `/talks/${talk.id}`}
                    className="block rounded-card border p-4 hover:bg-muted/40 transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                  >
                    <div className="flex items-baseline justify-between gap-3">
                      <span className="font-medium truncate">{talk.goal || talk.title}</span>
                      <span className="text-xs text-muted-foreground shrink-0">
                        {formatDate(talk.created_at)}
                      </span>
                    </div>
                    <p className="text-sm text-muted-foreground mt-1">{talkFacts(talk)}</p>
                  </Link>
                </li>
              ))}
            </ul>
          </section>
        </>
      )}
    </div>
  );
}
