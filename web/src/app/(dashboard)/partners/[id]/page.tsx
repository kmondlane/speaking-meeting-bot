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
import {
  HealthRing,
  InsightCard,
  lastContact,
  PartnerArtifactsSection,
  since,
  usePartnerHistory,
} from "@/components/partners/profile";
import {
  AnalysisInsightCard,
  AnalysisState,
  UndoInsight,
  usePartnerAnalysis,
} from "@/components/partners/analysis";
import type { Away } from "@/components/partners/keep-parts";
import { WriteOrCall } from "@/components/partners/write-or-call";
import { NextWith, SuggestionsState } from "@/components/write/suggestions";
import { ChatPanel, ComingUpPanel } from "@/components/partners/dashboard";
import { Fold } from "@/components/ui/fold";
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
 * PartnerPage answers "how are we, and what do I do next": who they are, the
 * status and why, the one next thing, then your goals with them, always, with
 * "Add goal". Everything else is folded to a heading and a short line, and
 * opens by itself when something in it shouldn't wait. That is also the order
 * on a phone; on a laptop the first two stand on the left.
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
        <div className="grid gap-6 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)] lg:items-start lg:gap-x-10">
          <div className="min-w-0 space-y-6">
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

            <Standing partner={data} />
          </div>

          <div className="min-w-0 space-y-6">
            <Lead key={data.id} partner={data} />

            {/* Always here, under the next thing: the goals with this person
                and "Add goal". */}
            <PartnerGoals partner={data} />

            <ComingUpPanel partner={data} />

            <div className="space-y-3">
              <KeepInMind partner={data} />
              <ChatPanel partner={data} />
              {data.talks.length > 0 && <CallsTogether partner={data} latestTalk={latestTalk} />}
              <PartnerArtifactsSection partner={data} />
              <Journey partner={data} />
            </div>

            {data.source !== "talk" && data.talks.length === 0 && <RemovePartner partner={data} />}
          </div>
        </div>
      )}
    </div>
  );
}

/** How the two of you are doing, and why, with when you were last in touch. */
function Standing({ partner }: { partner: PartnerDetail }) {
  const history = usePartnerHistory(partner).data;
  const contact = lastContact(partner.last_talk_at, history?.latest_at);
  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex flex-wrap items-center gap-3 font-serif text-xl">
          <h2 className="font-serif text-xl">How you two are doing</h2>
          <HealthBadge health={partner.health} />
        </CardTitle>
        <CardDescription>
          {partner.health.basis === "chat" || partner.health.basis === "chat_and_calls" ? (
            <>
              From your messages with {partner.name}: how warm they are, whether you both
              write, how often against your usual, plans you kept, and what&apos;s still
              open
              {partner.health.basis === "chat_and_calls" ? ", and from calls that count towards your status." : "."}
            </>
          ) : partner.remembered_talks > 0 ? (
            <>
              From your last {partner.health.talks_considered}{" "}
              {partner.health.talks_considered === 1 ? "call that counts" : "calls that count"}{" "}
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
        {partner.health.reason && partner.health.reasons[0]?.message !== partner.health.reason && (
          <p className="text-base leading-relaxed" data-testid="health-reason">
            {partner.health.reason}
          </p>
        )}
        {canDispute(partner.health) && (
          <NoteNotRight
            partnerId={partner.id}
            itemId={`status-${partner.health.status}`}
            noted={Boolean(partner.health.status_noted)}
            about={`the status, ${partner.health.label}`}
          />
        )}
        <HealthReasons
          reasons={partner.health.reasons}
          quotes={partner.health.quotes}
          name={partner.name}
          partnerId={canDispute(partner.health) ? partner.id : undefined}
          setAside={partner.health.set_aside}
        />
        {contact && (
          <p className="text-sm text-muted-foreground" data-testid="last-contact">
            Last contact: {since(contact.at)} ({contact.by})
          </p>
        )}
        {partner.health.private && partner.health.basis !== "calls" && (
          <p className="flex items-center gap-1.5 text-xs text-muted-foreground">
            <Lock className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
            Only you see this. {partner.name} never does.
          </p>
        )}
      </CardContent>
    </Card>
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

/** A planned or running call's goal is listed with the goals; here it goes by
 * its title, so the same goal isn't on the page twice. */
const NOT_OVER = new Set(["draft", "pending_consent", "ready", "in_progress", "paused", "ending"]);

/** The calls you had or planned, with what belongs to them: whether they count,
 * and the pair's WhatsApp chat. New notes from them open it. */
function CallsTogether({ partner, latestTalk }: { partner: PartnerDetail; latestTalk?: PartnerTalk }) {
  const { talks, unread_follow_ups: unread } = partner;
  const [all, setAll] = React.useState(false);
  const shown = all ? talks : talks.slice(0, TALKS_SHOWN);
  const open = talks.reduce((sum, t) => sum + t.open_follow_ups, 0);
  // Only calls that took place count; the list below also has planned and
  // declined ones.
  const held = partner.talk_count;
  const summary = [
    held > 0 ? `${held} ${held === 1 ? "call" : "calls"}` : "None held yet",
    open > 0 ? `${open} to follow up` : null,
    unread > 0 ? `${unread} new ${unread === 1 ? "note" : "notes"}` : null,
  ]
    .filter(Boolean)
    .join(" · ");
  return (
    <Fold
      id="talks"
      headingId="talks-heading"
      title="Calls together"
      summary={summary}
      attention={unread > 0}
      bodyClassName="space-y-3"
    >
      <ul className="space-y-2">
        {shown.map((talk) => (
          <li key={talk.id}>
            <Link
              href={talk.open_path || `/talks/${talk.id}`}
              className="block rounded-card border bg-card p-4 transition-colors hover:bg-muted/40 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
            >
              <div className="flex items-baseline justify-between gap-3">
                <span className="truncate font-medium">
                  {NOT_OVER.has(talk.status) ? talk.title || "A call" : talk.goal || talk.title}
                </span>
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
      <RememberToggle
        key={String(partner.you_remember)}
        partnerId={partner.id}
        partnerName={partner.name}
        rememberedBy={partner.you_remember ? ["creator"] : []}
      />
      {/* One WhatsApp chat per pair: the latest talk stands for it. */}
      {latestTalk && <WhatsAppChat talkId={latestTalk.id} />}
    </Fold>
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
