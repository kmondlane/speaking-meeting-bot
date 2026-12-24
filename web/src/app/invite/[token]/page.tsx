"use client";

import * as React from "react";
import { useParams } from "next/navigation";
import { useQuery, useMutation } from "@tanstack/react-query";
import { Mail, AlertCircle, CheckCircle2, Pause, PhoneOff, Play } from "lucide-react";
import {
  endTalk,
  getTalkByInviteToken,
  pauseTalk,
  recordConsent,
  resumeTalk,
} from "@/lib/api/talks";
import { parseError } from "@/lib/api";
import { givenName } from "@/lib/names";
import { ConsentForm } from "@/components/talk/consent-form";
import { StepInCard } from "@/components/talk/step-in-choice";
import { RecordingAgreement } from "@/components/talk/recording-agreement";
import { AfterTalk, HealthBadge, HealthReasons, WhatsAppChat } from "@/components/partners";
import { getHealthByInviteToken } from "@/lib/api/partners";
import { useTalkEvents } from "@/hooks/use-talk-events";
import { useInterventionStore } from "@/stores/intervention-store";
import { InterventionOverlay } from "@/components/intervention/intervention-overlay";
import { SafetyFold } from "@/components/safety/safety-help";
import { SummaryNote } from "@/components/recap/summary-note";
import { useCallSummary } from "@/components/recap/use-call-summary";
import type { Intervention } from "@/types/intervention";
import { Button } from "@/components/ui/button";
import { KeepOnAccount } from "@/components/account";
import { TalkPrep } from "@/components/prep/talk-prep";
import Link from "next/link";
import type { Talk, ConsentRequest, StepInChoice } from "@/lib/api/types";

/**
 * InvitePage - Partner invitation landing page.
 *
 * Partners arrive here via an invite link (e.g., /invite/abc123).
 * They can view talk details and accept or decline the invitation.
 */
export default function InvitePage() {
  const params = useParams();
  const token = params.token as string;

  const [consentResult, setConsentResult] = React.useState<
    "accepted" | "declined" | null
  >(null);

  // Fetch talk data using the invite token
  const {
    data: talk,
    isLoading,
    error,
    refetch,
  } = useQuery<Talk, Error>({
    queryKey: ["talk", "invite", token],
    queryFn: () => getTalkByInviteToken(token),
    enabled: !!token,
    retry: false,
    // While the talk runs, keep its status current for the partner's controls.
    // The live connection below says when it starts.
    refetchInterval: (query) => {
      const status = query.state.data?.status;
      return status === "in_progress" || status === "paused" ? 10_000 : false;
    },
  });

  // Once they have accepted, follow the call: its state and Diadi's cards.
  const accepted =
    consentResult === "accepted" ||
    !!talk?.participants.some((p) => p.role === "invitee" && p.consented);
  const running = talk?.status === "in_progress" || talk?.status === "paused";
  const pushIntervention = useInterventionStore((state) => state.push);
  const closeIntervention = useInterventionStore((state) => state.close);
  const clearInterventions = useInterventionStore((state) => state.clear);
  const { acknowledgeIntervention } = useTalkEvents(
    talk && accepted && talk.status !== "ended" && talk.status !== "archived" ? talk.id : null,
    {
      inviteToken: token,
      handlers: {
        onTalkState: () => void refetch(),
        onIntervention: (data: Intervention) => {
          // The server sends snake_case fields.
          const raw = data as Intervention & { created_at?: string };
          pushIntervention({ ...data, createdAt: raw.created_at ?? new Date().toISOString() });
        },
        onInterventionClosed: (data) => closeIntervention(data.interventionId),
      },
    },
  );
  // A card belongs to the call while it runs.
  React.useEffect(() => {
    if (!running) return;
    return () => clearInterventions();
  }, [running, clearInterventions]);

  // Consent mutation
  const consentMutation = useMutation({
    mutationFn: async ({
      talkId,
      data,
    }: {
      talkId: string;
      data: ConsentRequest;
    }) => recordConsent(talkId, data),
    // What's kept may have changed since they read it: show it as it is now.
    onError: () => refetch(),
    onSuccess: (_response, variables) => {
      if (variables.data.consented) {
        // The partner stays on their invite link: it's their way back in,
        // unless they keep the talk on an account.
        setConsentResult("accepted");
        refetch();
      } else {
        setConsentResult("declined");
      }
    },
  });

  // Get the creator's name from participants
  const getCreatorName = (): string => {
    if (!talk?.participants) return "Someone";
    const creator = talk.participants.find((p) => p.role === "creator");
    return givenName(creator?.name) ?? "Someone";
  };

  // Handle accept
  const handleAccept = async (
    inviteeName: string,
    remember: boolean,
    stepIn?: StepInChoice[],
  ) => {
    if (!talk) return;

    consentMutation.mutate({
      talkId: talk.id,
      data: {
        invite_token: token,
        invitee_name: inviteeName,
        consented: true,
        // The form only lets them accept with the box ticked.
        recording_agreed: true,
        agreed_to: talk.recording_terms?.key,
        remember,
        step_in: stepIn,
      },
    });
  };

  // Handle decline
  const handleDecline = async () => {
    if (!talk) return;

    await consentMutation.mutateAsync({
      talkId: talk.id,
      data: {
        invite_token: token,
        invitee_name: "", // Name not needed for decline
        consented: false,
      },
    });
  };

  const failure = consentMutation.isError
    ? parseError(consentMutation.error).message
    : undefined;

  // Loading state
  if (isLoading) {
    return (
      <div className="min-h-screen bg-background flex items-center justify-center">
        <div className="text-center space-y-4">
          <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-primary mx-auto" />
          <p className="text-muted-foreground">Loading invitation...</p>
        </div>
      </div>
    );
  }

  // Error state - invalid or expired token
  if (error || !talk) {
    return (
      <div className="min-h-screen bg-background flex items-center justify-center p-6">
        <div className="text-center space-y-4 max-w-md">
          <div className="mx-auto w-12 h-12 rounded-full bg-destructive/10 flex items-center justify-center">
            <AlertCircle className="h-6 w-6 text-destructive" />
          </div>
          <h1 className="font-serif text-2xl font-semibold">
            Invalid Invitation
          </h1>
          <p className="text-muted-foreground">
            This invitation link is invalid or has expired. Please ask the
            person who invited you to send a new link.
          </p>
          <Button asChild variant="outline">
            <Link href="/">Go to Home</Link>
          </Button>
        </div>
      </div>
    );
  }

  // Talk ended: the partner follows up, checks in and chooses whether Diadi
  // remembers the talk, and sees the same status the creator does
  if (talk.status === "ended") {
    const creator = talk.participants.find((p) => p.role === "creator");
    return (
      <div className="min-h-screen bg-background">
        <div className="page page-narrow space-y-4">
          <header className="pb-2">
            <h1 className="font-serif text-3xl font-semibold">
              Your call with {givenName(creator?.name) ?? "them"}
            </h1>
            {talk.goal && <p className="mt-1 text-muted-foreground">{talk.goal}</p>}
          </header>
          <SharedSummary talkId={talk.id} inviteToken={token} />
          <AfterTalk
            talkId={talk.id}
            partnerName={givenName(creator?.name) ?? "the other person"}
            rememberedBy={talk.remembered_by ?? []}
            inviteToken={token}
          />
          <SharedHealth inviteToken={token} creatorName={getCreatorName()} />
          <KeepOnAccount talkId={talk.id} inviteToken={token} />
        </div>
      </div>
    );
  }

  // Talk cancelled, or already started without this partner. A partner who
  // accepted gets the meeting link below instead.
  const partnerAccepted = talk.participants.some((p) => p.role === "invitee" && p.consented);
  if (
    talk.status === "archived" ||
    ((talk.status === "in_progress" || talk.status === "paused") && !partnerAccepted)
  ) {
    return (
      <div className="min-h-screen bg-background flex items-center justify-center p-6">
        <div className="text-center space-y-4 max-w-md">
          <div className="mx-auto w-12 h-12 rounded-full bg-status-warning/10 flex items-center justify-center">
            <AlertCircle className="h-6 w-6 text-status-warning" />
          </div>
          <h1 className="font-serif text-2xl font-semibold">
            Call No Longer Available
          </h1>
          <p className="text-muted-foreground">
            {talk.status === "archived"
              ? "This call has been cancelled."
              : "This call has already started."}
          </p>
          <Button asChild variant="outline">
            <Link href="/">Go to Home</Link>
          </Button>
        </div>
      </div>
    );
  }

  // Accepted, now or on an earlier visit: what's next, and keeping the talk
  const invitee = talk.participants.find((p) => p.role === "invitee");
  if (accepted) {
    return (
      <div className="min-h-screen bg-background">
        <div className="page page-narrow space-y-4">
          {/* In the page, so it never covers Pause or End. */}
          {running && (
            <InterventionOverlay
              inline
              onDismiss={acknowledgeIntervention}
              onTakeBreak={() => {
                if (talk.status !== "in_progress") return;
                pauseTalk(talk.id, token, true).then(
                  () => refetch(),
                  (err) => console.error("Failed to take a break:", err),
                );
              }}
            />
          )}
          <div className="text-center space-y-4 pb-2">
            <div className="mx-auto w-12 h-12 rounded-full bg-status-active/10 flex items-center justify-center">
              <CheckCircle2 className="h-6 w-6 text-status-active" />
            </div>
            <h1 className="font-serif text-2xl font-semibold">
              You&apos;re All Set!
            </h1>
            <p className="text-muted-foreground">
              You&apos;ve accepted {getCreatorName()}&apos;s invitation to talk about: {talk.goal}
            </p>
            {talk.scheduled_at && (
              <p className="text-sm">
                {new Date(talk.scheduled_at).toLocaleString(undefined, {
                  dateStyle: "medium",
                  timeStyle: "short",
                })}
              </p>
            )}
            {talk.meeting_url && /^https?:\/\//i.test(talk.meeting_url) && (
              <Button asChild>
                <a href={talk.meeting_url} target="_blank" rel="noopener noreferrer">
                  Open the meeting
                </a>
              </Button>
            )}
            <p className="text-sm text-muted-foreground">
              {running
                ? "Your call is under way. Join with the meeting link."
                : "Come back to this link after the call for what you agreed."}
            </p>
            {running && (
              <PartnerControls
                talkId={talk.id}
                inviteToken={token}
                paused={talk.status === "paused"}
                pausedBy={talk.paused_by ?? null}
                resumeRequestedBy={talk.resume_requested_by ?? []}
                creatorName={getCreatorName()}
                onChange={() => refetch()}
              />
            )}
          </div>
          {/* Accepted before Diadi asked about the recording: it asks now. */}
          {invitee && !invitee.recording_agreed_at && (
            <RecordingAgreement
              talkId={talk.id}
              inviteToken={token}
              agreed={false}
              remembered={talk.remembered_by?.includes("invitee")}
              onAgreed={() => refetch()}
              terms={talk.recording_terms}
            />
          )}
          {/* Before the call: what you both picked, and your own answer to change. */}
          {talk.step_in_view && (talk.status === "pending_consent" || talk.status === "ready") && (
            <StepInCard
              talkId={talk.id}
              view={talk.step_in_view}
              inviteToken={token}
              partnerName={getCreatorName()}
              onChanged={() => refetch()}
            />
          )}
          {/* Nothing to fill in while the call runs. */}
          {running ? (
            <SafetyFold />
          ) : (
            <>
              <TalkPrep talkId={talk.id} partnerName={getCreatorName()} inviteToken={token} />
              <WhatsAppChat talkId={talk.id} inviteToken={token} />
            </>
          )}
          <KeepOnAccount talkId={talk.id} inviteToken={token} />
        </div>
      </div>
    );
  }

  // Consent declined state
  if (consentResult === "declined") {
    return (
      <div className="min-h-screen bg-background flex items-center justify-center p-6">
        <div className="text-center space-y-4 max-w-md">
          <h1 className="font-serif text-2xl font-semibold">
            Invitation Declined
          </h1>
          <p className="text-muted-foreground">
            You&apos;ve declined this invitation. We don&apos;t send them a message or ask
            you why. The call shows as archived to them.
          </p>
          <Button asChild variant="outline">
            <Link href="/">Go to Home</Link>
          </Button>
        </div>
      </div>
    );
  }

  // Main invitation view
  return (
    <div className="min-h-screen bg-background">
      {/* Mobile Layout */}
      <div className="md:hidden flex flex-col min-h-screen">
        {/* Header */}
        <header className="flex flex-col items-center pt-8 pb-4 px-6 text-center">
          <h1 className="font-serif text-3xl font-semibold mb-2">
            You&apos;re Invited.
          </h1>
          <p className="text-muted-foreground">
            {getCreatorName()} has invited you to a call on Diadi.
          </p>
        </header>

        {/* Content */}
        <main className="flex-1 px-6 pb-[max(2rem,env(safe-area-inset-bottom))] flex flex-col items-center">
          <ConsentForm
            inviterName={getCreatorName()}
            goal={talk.goal}
            scheduledAt={talk.scheduled_at}
            durationMinutes={talk.duration_minutes}
            meetingUrl={talk.meeting_url}
            activity={talk.facilitator?.activity}
            asksStepIn={!!talk.step_in_view}
            terms={talk.recording_terms}
            failure={failure}
            kind={talk.facilitator?.kind}
            onAccept={handleAccept}
            onDecline={handleDecline}
            isSubmitting={consentMutation.isPending}
          />
          {/* Who is asking, for someone who has never heard of Diadi. */}
          <p className="mt-8 max-w-lg text-center text-sm leading-relaxed text-muted-foreground">
            Diadi helps people look after the relationships that matter to them.
          </p>
        </main>
      </div>

      {/* Desktop Layout - Split View */}
      <div className="hidden md:flex min-h-screen">
        {/* Left Panel - Hero */}
        <div className="flex-1 flex flex-col justify-center px-12 lg:px-20">
          <div className="max-w-lg">
            <div className="w-14 h-14 rounded-full bg-secondary/10 flex items-center justify-center mb-6">
              <Mail className="h-7 w-7 text-secondary" />
            </div>
            <h1 className="font-serif text-4xl lg:text-5xl font-semibold mb-4">
              You&apos;re Invited.
            </h1>
            <p className="text-lg text-muted-foreground mb-8">
              {getCreatorName()} has invited you to a call on Diadi.
            </p>
            <p className="text-sm text-muted-foreground">
              Diadi helps people look after the relationships that matter to
              them.
            </p>
          </div>
        </div>

        {/* Right Panel - Form */}
        <div className="flex-1 flex items-center justify-center p-8 bg-muted/30">
          <ConsentForm
            inviterName={getCreatorName()}
            goal={talk.goal}
            scheduledAt={talk.scheduled_at}
            durationMinutes={talk.duration_minutes}
            meetingUrl={talk.meeting_url}
            activity={talk.facilitator?.activity}
            asksStepIn={!!talk.step_in_view}
            terms={talk.recording_terms}
            failure={failure}
            kind={talk.facilitator?.kind}
            onAccept={handleAccept}
            onDecline={handleDecline}
            isSubmitting={consentMutation.isPending}
          />
        </div>
      </div>
    </div>
  );
}

/** The same summary the person who set up the call reads. */
function SharedSummary({ talkId, inviteToken }: { talkId: string; inviteToken: string }) {
  const { data } = useCallSummary(talkId, true, inviteToken);
  // Older stored summaries weren't written from anything said: never show them here.
  if (!data || data.unheard) return null;
  return (
    <section aria-label="Call summary" className="rounded-card border p-4 space-y-2">
      <h2 className="font-serif text-lg font-semibold">Call summary</h2>
      <p className="text-sm">{data.consensus_summary}</p>
      <SummaryNote writing={data.writing} fromTranscript={data.from_transcript} />
    </section>
  );
}

/** How the two of you are doing, from the calls you both let Diadi remember. */
function SharedHealth({ inviteToken, creatorName }: { inviteToken: string; creatorName: string }) {
  const { data } = useQuery({
    queryKey: ["partners", "invite", inviteToken],
    queryFn: () => getHealthByInviteToken(inviteToken),
  });
  if (!data) return null;
  return (
    <div className="rounded-card border p-4 space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="font-serif text-lg font-semibold">How you two are doing</h2>
        <HealthBadge health={data} />
      </div>
      <HealthReasons reasons={data.reasons} />
      <p className="text-xs text-muted-foreground">
        This comes from calls you both let Diadi remember. {creatorName} may see more on their
        side. Neither of you sees the other&apos;s answers.
      </p>
    </div>
  );
}

/**
 * Either person can pause the AI facilitator or end the talk, not only the
 * person who started it. Pausing works at once; the facilitator comes back
 * only when both have asked.
 */
function PartnerControls({
  talkId,
  inviteToken,
  paused,
  pausedBy,
  resumeRequestedBy,
  creatorName,
  onChange,
}: {
  talkId: string;
  inviteToken: string;
  paused: boolean;
  pausedBy: string | null;
  resumeRequestedBy: string[];
  creatorName: string;
  onChange: () => void;
}) {
  const iAsked = resumeRequestedBy.includes("invitee");
  const theyAsked = resumeRequestedBy.includes("creator");
  const pausedNote = !paused
    ? null
    : iAsked
      ? `Waiting for ${creatorName} to agree to bring the facilitator back.`
      : theyAsked
        ? `${creatorName} wants to bring the facilitator back.`
        : pausedBy === "invitee"
          ? "You paused the facilitator. It comes back when you both agree."
          : pausedBy === "creator"
            ? `${creatorName} paused the facilitator. It comes back when you both agree.`
            : "The facilitator is paused. It comes back when you both agree.";
  const [error, setError] = React.useState<string | null>(null);
  const action = useMutation({
    mutationFn: (kind: "pause" | "resume" | "end"): Promise<unknown> =>
      kind === "pause"
        ? pauseTalk(talkId, inviteToken)
        : kind === "resume"
          ? resumeTalk(talkId, inviteToken)
          : endTalk(talkId, inviteToken),
    onSuccess: () => {
      setError(null);
      onChange();
    },
    onError: (err) => setError(parseError(err).message),
  });

  return (
    <div className="mx-auto w-full max-w-sm space-y-2">
      {/* Same order and weight as the live page: pause or resume first, end talk below it. */}
      <Button
        className="w-full"
        variant={paused && !iAsked ? "default" : "outline"}
        disabled={action.isPending || iAsked}
        onClick={() => action.mutate(paused ? "resume" : "pause")}
      >
        {paused ? <Play aria-hidden="true" /> : <Pause aria-hidden="true" />}
        {!paused
          ? "Pause the facilitator"
          : iAsked
            ? "Waiting for agreement"
            : theyAsked
              ? "Agree to resume"
              : "Resume the facilitator"}
      </Button>
      {pausedNote && (
        <p className="text-sm text-muted-foreground" role="status">
          {pausedNote}
        </p>
      )}
      <Button
        className="w-full border-destructive/40 text-destructive hover:bg-destructive/10 hover:text-destructive"
        variant="outline"
        disabled={action.isPending}
        onClick={() => action.mutate("end")}
      >
        <PhoneOff aria-hidden="true" />
        End the call
      </Button>
      {error && (
        <p className="text-sm text-status-error" role="alert">
          {error}
        </p>
      )}
    </div>
  );
}
