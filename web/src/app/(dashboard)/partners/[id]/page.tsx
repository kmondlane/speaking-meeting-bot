"use client";

import * as React from "react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, ArrowRight } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { InlineErrorFallback } from "@/components/error";
import {
  HealthBadge,
  HealthReasons,
  PartnerAvatar,
  RememberToggle,
  WhatsAppChat,
} from "@/components/partners";
import { Relationship } from "@/components/partners/relationship";
import { PartnerGoals } from "@/components/goals/proposals";
import { HealthRing, InsightCard, PartnerArtifactsSection } from "@/components/partners/profile";
import { AnalysisInsightCard, AnalysisState, usePartnerAnalysis } from "@/components/partners/analysis";
import { NextWith, SuggestionsState, writePath } from "@/components/write/suggestions";
import {
  AtAGlance,
  ChatPanel,
  ComingUpPanel,
  GrowthPanel,
} from "@/components/partners/dashboard";
import { Journey } from "@/components/partners/journey";
import { getPartner, parseError, removePartner, shouldRetryQuery } from "@/lib/api";
import type { PartnerDetail, PartnerTalk } from "@/lib/api/types";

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
 * PartnerPage is a dashboard of how a pair is doing: the status and why on
 * the left; on the right, counts at a glance and a panel for each thing that
 * used to be its own page (growth path, chat history, the next talk's
 * preparation), each opening onto the full page for detail. The whole
 * journey is open across the bottom.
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
    <div className="page page-wide space-y-6">
      <Button asChild variant="ghost" size="sm" className="md:min-h-11">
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
        <div className="grid gap-6 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)] lg:grid-rows-[auto_1fr] lg:items-start lg:gap-x-10">
          {/* On a laptop: who they are and how you two are doing on the left,
              the dashboard on the right. On a phone the right column opens
              up (display: contents) so the order is: who, lead card, the
              dashboard at a glance, how you two are doing, then the rest. */}
          <div className="order-1 min-w-0 space-y-6 lg:order-none lg:col-start-1 lg:row-start-1">
            <header className="flex flex-col items-center gap-3 text-center">
              <HealthRing health={data.health}>
                <PartnerAvatar
                  partnerId={data.id}
                  name={data.name}
                  hasPhoto={data.has_photo}
                  className="h-28 w-28 text-4xl shadow-card ring-4 ring-card"
                />
              </HealthRing>
              <h1 className="mt-3 font-serif text-3xl font-semibold">{data.name}</h1>
              {data.source === "whatsapp_import" && (
                <span className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-widest text-status-active">
                  <span aria-hidden="true" className="h-2 w-2 rounded-full bg-status-active" />
                  Connected
                </span>
              )}
              <Relationship partner={data} />
            </header>

            <Lead partner={data} />
            <PartnerGoals partner={data} />
          </div>

          <div className="contents lg:col-start-2 lg:row-span-2 lg:row-start-1 lg:block lg:min-w-0 lg:space-y-6">
            <div className="order-2 min-w-0 space-y-6 lg:order-none">
              <AtAGlance partner={data} />
              {/* Two panels a row where there's room: a tablet, and a
                  laptop wide enough for its right column to hold them. */}
              <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-1 min-[1400px]:grid-cols-2">
                <ComingUpPanel partner={data} />
                <GrowthPanel partner={data} />
                <ChatPanel partner={data} />
              </div>
            </div>

            <div className="order-4 min-w-0 space-y-6 lg:order-none">
              {data.talks.length > 0 && <TalksTogether talks={data.talks} />}

              <PartnerArtifactsSection partner={data} />

              {data.talks.length > 0 && (
                <RememberToggle
                  key={String(data.you_remember)}
                  partnerId={data.id}
                  partnerName={data.name}
                  rememberedBy={data.you_remember ? ["creator"] : []}
                />
              )}

              {/* One WhatsApp chat per pair: the latest talk stands for it. */}
              {latestTalk && <WhatsAppChat talkId={latestTalk.id} />}

              {data.source !== "talk" && data.talks.length === 0 && <RemovePartner partner={data} />}
            </div>
          </div>

          <div className="order-3 min-w-0 lg:order-none lg:col-start-1 lg:row-start-2">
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
          </div>
        </div>
      )}

      {data && (
        <div className="border-t border-border pt-8">
          <Journey partner={data} />
        </div>
      )}
    </div>
  );
}

/**
 * The cards under the header. First the one best thing to do next with this
 * person, when Diadi has a message to suggest; then the insight from your
 * chat when Diadi has read it, otherwise what's known for certain, or the
 * way to a first talk. Someone you added can always be written to.
 */
function Lead({ partner }: { partner: PartnerDetail }) {
  const analysis = usePartnerAnalysis(partner).data;
  const read = analysis?.status === "ready" && analysis.insight ? analysis : undefined;
  const suggests = analysis?.status === "ready" && analysis.suggestions.length > 0;
  return (
    <>
      {analysis && suggests && <NextWith partner={partner} analysis={analysis} />}
      {analysis && !suggests && <SuggestionsState partner={partner} analysis={analysis} />}
      {partner.source !== "talk" && !suggests && (
        <Link
          href={writePath(partner.id)}
          className="flex min-h-12 items-center justify-between gap-2 rounded-full border border-border bg-card px-6 text-base font-bold transition-colors hover:bg-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2"
        >
          Write to {partner.name.trim().split(/\s+/)[0] || partner.name}
          <ArrowRight className="h-5 w-5" aria-hidden="true" />
        </Link>
      )}
      {read ? (
        <AnalysisInsightCard partner={partner} analysis={read} />
      ) : partner.talk_count === 0 ? (
        <FirstTalk partner={partner} />
      ) : (
        <InsightCard partner={partner} />
      )}
      <AnalysisState partner={partner} analysis={analysis} />
    </>
  );
}

const TALKS_SHOWN = 3;

/** The latest talks with their facts; the rest a tap away on the same page. */
function TalksTogether({ talks }: { talks: PartnerTalk[] }) {
  const [all, setAll] = React.useState(false);
  const shown = all ? talks : talks.slice(0, TALKS_SHOWN);
  return (
    <section id="talks" aria-labelledby="talks-heading" className="scroll-mt-24 space-y-3">
      <h2 id="talks-heading" className="font-serif text-xl font-semibold">
        Talks together
      </h2>
      <ul className="space-y-2">
        {shown.map((talk) => (
          <li key={talk.id}>
            <Link
              href={talk.open_path || `/talks/${talk.id}`}
              className="block rounded-card border bg-card p-4 transition-colors hover:bg-muted/40 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
            >
              <div className="flex items-baseline justify-between gap-3">
                <span className="truncate font-medium">{talk.goal || talk.title}</span>
                <span className="shrink-0 text-xs text-muted-foreground">{formatDate(talk.created_at)}</span>
              </div>
              <p className="mt-1 text-sm text-muted-foreground">{talkFacts(talk)}</p>
            </Link>
          </li>
        ))}
      </ul>
      {talks.length > TALKS_SHOWN && (
        <Button
          variant="ghost"
          size="sm"
          className="md:min-h-11"
          aria-expanded={all}
          onClick={() => setAll((v) => !v)}
        >
          {all ? "Show fewer" : `Show all ${talks.length} talks`}
        </Button>
      )}
    </section>
  );
}

/** Someone you added and haven't talked with yet: the way to a first talk. */
function FirstTalk({ partner }: { partner: PartnerDetail }) {
  const firstName = partner.name.trim().split(/\s+/)[0] || partner.name;
  return (
    <section
      aria-labelledby="first-talk-title"
      className="relative overflow-hidden rounded-[24px] bg-card p-6 shadow-card md:p-8"
    >
      <h2 id="first-talk-title" className="font-serif text-2xl font-bold">
        No talks with {firstName} yet
      </h2>
      <p className="mt-2 text-muted-foreground">
        Start one when you&apos;re ready. Diadi invites {firstName} and keeps the talk fair for
        both of you.
      </p>
      <Link
        href={`/talks/new?partner=${encodeURIComponent(partner.id)}`}
        className="mt-6 flex min-h-12 w-full items-center justify-center gap-2 rounded-xl bg-primary py-3.5 text-base font-semibold text-primary-foreground transition-colors hover:bg-secondary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 sm:w-auto sm:px-10"
      >
        Start talk with {firstName}
        <ArrowRight className="h-5 w-5" aria-hidden="true" />
      </Link>
    </section>
  );
}

/** Remove someone you added, with what you wrote and their picture. */
function RemovePartner({ partner }: { partner: PartnerDetail }) {
  const router = useRouter();
  const queryClient = useQueryClient();
  const [confirming, setConfirming] = React.useState(false);
  const remove = useMutation({
    mutationFn: () => removePartner(partner.id),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["partners"] });
      router.push("/partners");
    },
  });
  if (!confirming) {
    return (
      <Button
        variant="ghost"
        size="sm"
        className="text-muted-foreground md:min-h-11"
        onClick={() => setConfirming(true)}
      >
        Remove {partner.name}
      </Button>
    );
  }
  return (
    <div role="group" aria-label={`Remove ${partner.name}`} className="space-y-3 rounded-card border p-4">
      <p className="text-sm">
        Remove {partner.name} from Diadi? What you wrote about them and their picture are deleted
        {partner.source === "whatsapp_import"
          ? ", and so are the messages brought in from WhatsApp."
          : "."}
      </p>
      {remove.error && (
        <p role="alert" className="text-sm text-destructive">
          {parseError(remove.error).message}
        </p>
      )}
      <div className="flex gap-2">
        <Button
          variant="destructive"
          size="sm"
          className="md:min-h-11"
          disabled={remove.isPending}
          onClick={() => remove.mutate()}
        >
          {remove.isPending ? "Removing…" : "Remove"}
        </Button>
        <Button variant="ghost" size="sm" className="md:min-h-11" onClick={() => setConfirming(false)}>
          Keep
        </Button>
      </div>
    </div>
  );
}
