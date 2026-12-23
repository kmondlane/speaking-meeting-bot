"use client";

import * as React from "react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Lock } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { InlineErrorFallback } from "@/components/error";
import {
  HealthBadge,
  HealthReasons,
  PartnerAvatar,
  RememberToggle,
  WhatsAppChat,
  canDispute,
} from "@/components/partners";
import { NoteNotRight } from "@/components/partners/not-right";
import { PartnerName } from "@/components/partners/name";
import { Relationship } from "@/components/partners/relationship";
import { PartnerGoals } from "@/components/goals/proposals";
import { HealthRing, InsightCard, PartnerArtifactsSection } from "@/components/partners/profile";
import {
  AnalysisInsightCard,
  AnalysisState,
  UndoInsight,
  usePartnerAnalysis,
} from "@/components/partners/analysis";
import type { Away } from "@/components/partners/keep-parts";
import { WriteOrCall } from "@/components/partners/write-or-call";
import { NextWith, SuggestionsState } from "@/components/write/suggestions";
import {
  AtAGlance,
  ChatPanel,
  ComingUpPanel,
  GrowthPanel,
} from "@/components/partners/dashboard";
import { KeepInMind } from "@/components/partners/keep-in-mind";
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
  if (!talk.remembered) facts.push("not counted towards your status");
  return facts.join(" · ");
}

/**
 * PartnerPage is a dashboard of how a pair is doing: the status and why on
 * the left; on the right, counts at a glance and a panel for each thing that
 * used to be its own page (growth path, chat history, the next talk's
 * preparation), each opening onto the full page for detail. Your goals with
 * them sit under the lead card, always, with "Add goal". The whole journey is
 * open across the bottom.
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
          People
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
              <PartnerName partner={data} />
              {data.source === "whatsapp_import" && (
                <span className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-widest text-status-active">
                  <span aria-hidden="true" className="h-2 w-2 rounded-full bg-status-active" />
                  From your phone
                </span>
              )}
              <Relationship partner={data} />
            </header>

            <Lead key={data.id} partner={data} />

            {/* Always here, right under the lead card, on a phone and a
                laptop alike: the goals with this person and "Add goal". */}
            <PartnerGoals partner={data} />
          </div>

          <div className="contents lg:col-start-2 lg:row-span-2 lg:row-start-1 lg:flex lg:min-w-0 lg:flex-col lg:gap-6">
            <div className="order-2 min-w-0 space-y-6 lg:order-1">
              <AtAGlance partner={data} />
              <KeepInMind partner={data} />
              {/* Two panels a row where there's room: a tablet, and a
                  laptop wide enough for its right column to hold them. */}
              <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-1 min-[1400px]:grid-cols-2">
                <ComingUpPanel partner={data} />
                <GrowthPanel partner={data} />
                <ChatPanel partner={data} />
              </div>
            </div>

            <div className="order-4 min-w-0 space-y-6 empty:hidden lg:order-3">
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
                  {data.health.basis === "chat" || data.health.basis === "chat_and_calls" ? (
                    <>
                      From your messages with {data.name}: how warm they are, whether you both
                      write, how often against your usual, plans you kept, and what&apos;s still
                      open
                      {data.health.basis === "chat_and_calls" ? ", and from calls that count towards your status." : "."}
                    </>
                  ) : data.remembered_talks > 0 ? (
                    <>
                      From your last {data.health.talks_considered}{" "}
                      {data.health.talks_considered === 1 ? "call that counts" : "calls that count"}{" "}
                      towards your status: how you each felt afterwards, how evenly you shared the talking, and whether you
                      reached agreements.
                    </>
                  ) : (
                    <>
                      From the messages you bring in, and from calls you&apos;ve both agreed Diadi
                      may remember.
                    </>
                  )}
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-4">
                {data.health.reason && data.health.reasons[0]?.message !== data.health.reason && (
                  <p className="text-base leading-relaxed" data-testid="health-reason">
                    {data.health.reason}
                  </p>
                )}
                {canDispute(data.health) && (
                  <NoteNotRight
                    partnerId={data.id}
                    itemId={`status-${data.health.status}`}
                    noted={Boolean(data.health.status_noted)}
                    about={`the status, ${data.health.label}`}
                  />
                )}
                <HealthReasons
                  reasons={data.health.reasons}
                  quotes={data.health.quotes}
                  name={data.name}
                  partnerId={canDispute(data.health) ? data.id : undefined}
                  setAside={data.health.set_aside}
                />
                {data.health.private && data.health.basis !== "calls" && (
                  <p className="flex items-center gap-1.5 text-xs text-muted-foreground">
                    <Lock className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                    Only you see this. {data.name} never does.
                  </p>
                )}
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
 * chat when Diadi has read it, otherwise what's known for certain. Writing is
 * the thing to do, offered once: in the suggestion, or else in the card. A call
 * stands beside it only when the read says one is needed; otherwise it is a
 * quiet link.
 */
function Lead({ partner }: { partner: PartnerDetail }) {
  const analysis = usePartnerAnalysis(partner).data;
  const ready = analysis?.status === "ready" ? analysis : undefined;
  const suggests = ready !== undefined && ready.suggestions.length > 0;
  const point = ready?.proposed_goal ?? ready?.next_steps[0];
  // The insight just marked as not looking right, so it can be brought back.
  const [gone, setGone] = React.useState<Away | null>(null);
  const actions = suggests ? null : (
    <WriteOrCall
      partner={partner}
      about={point?.goal}
      way={point?.way === "call" ? "call" : null}
      either={ready?.safety}
    />
  );
  return (
    <>
      {ready && suggests && <NextWith partner={partner} analysis={ready} />}
      {ready && !suggests && <SuggestionsState partner={partner} analysis={ready} />}
      {gone && <UndoInsight partnerId={partner.id} gone={gone} onDone={() => setGone(null)} />}
      {ready?.insight ? (
        <AnalysisInsightCard partner={partner} analysis={ready} onNotRight={setGone}>
          {actions}
        </AnalysisInsightCard>
      ) : partner.talks.length === 0 ? (
        <FirstStep partner={partner}>{actions}</FirstStep>
      ) : (
        <InsightCard partner={partner}>{actions}</InsightCard>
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
        Calls together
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
          {all ? "Show fewer" : `Show all ${talks.length} calls`}
        </Button>
      )}
    </section>
  );
}

/** Someone you have no calls with yet: start with a message. */
function FirstStep({ partner, children }: { partner: PartnerDetail; children: React.ReactNode }) {
  const firstName = partner.name.trim().split(/\s+/)[0] || partner.name;
  return (
    <section
      aria-labelledby="first-step-title"
      className="relative overflow-hidden rounded-[24px] bg-card p-6 shadow-card md:p-8"
    >
      <h2 id="first-step-title" className="font-serif text-2xl font-bold">
        Start with {firstName}
      </h2>
      <p className="mt-2 text-muted-foreground">
        Say what you&apos;d like to tell {firstName} and Diadi helps you find the words. You send
        the message yourself.
      </p>
      <div className="mt-6">{children}</div>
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
