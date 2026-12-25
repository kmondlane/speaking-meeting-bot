/**
 * Talk Detail Page
 *
 * Unified talk detail view that shows different content based on status:
 * - draft/pending_consent/ready: Waiting room view
 * - in_progress/paused: Redirect to live talk
 * - ended: Post-talk summary with full recap UI
 * - archived: Archived talk view
 */

'use client';

import { useEffect, useState, useCallback, Suspense, lazy, type JSX } from 'react';
import { useParams, useRouter } from 'next/navigation';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { getTalk, startTalk } from '@/lib/api/talks';
import { SummaryNote, UnheardLabel } from '@/components/recap/summary-note';
import { useCallSummary } from '@/components/recap/use-call-summary';
import { TalkPrep } from '@/components/prep/talk-prep';
import { CallLinks } from '@/components/talk/call-links';
import { WaitingRoom, type ReadinessItem } from '@/components/talk/waiting-room';
import { RecordingAgreement } from '@/components/talk/recording-agreement';
import { RecordingChoiceCard } from '@/components/talk/recording-choice';
import { StepInCard } from '@/components/talk/step-in-choice';
import { Button } from '@/components/ui/button';
import { cn } from '@/lib/utils';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import type { Talk as ApiTalk, TalkSummary as ApiTalkSummary } from '@/lib/api/types';
import type { Talk, TalkStatus, TalkSummary } from '@/types/talk';
import { AfterTalk, WhatsAppChat } from '@/components/partners';

// Lazy load recap components - only needed for ended sessions
const SynthesisBoard = lazy(() => import('@/components/recap/synthesis-board').then(m => ({ default: m.SynthesisBoard })));
const SynthesisBoardSkeleton = lazy(() => import('@/components/recap/synthesis-board').then(m => ({ default: m.SynthesisBoardSkeleton })));
const KeyAgreements = lazy(() => import('@/components/recap/key-agreements').then(m => ({ default: m.KeyAgreements })));
const KeyAgreementsSkeleton = lazy(() => import('@/components/recap/key-agreements').then(m => ({ default: m.KeyAgreementsSkeleton })));
const ActionItems = lazy(() => import('@/components/recap/action-items').then(m => ({ default: m.ActionItems })));
const ActionItemsSkeleton = lazy(() => import('@/components/recap/action-items').then(m => ({ default: m.ActionItemsSkeleton })));
const RatingPromptSkeleton = lazy(() => import('@/components/recap/rating-prompt').then(m => ({ default: m.RatingPromptSkeleton })));

// =============================================================================
// Helper Functions
// =============================================================================

/**
 * Transform API talk (snake_case) to frontend talk (camelCase)
 */
function transformTalk(apiTalk: ApiTalk): Talk {
  return {
    id: apiTalk.id,
    title: apiTalk.title,
    goal: apiTalk.goal,
    relationshipContext: apiTalk.relationship_context,
    partnerName: apiTalk.partner_name,
    partnerId: apiTalk.partner_id ?? undefined,
    platform: apiTalk.platform,
    meetingUrl: apiTalk.meeting_url,
    durationMinutes: apiTalk.duration_minutes,
    scheduledAt: apiTalk.scheduled_at,
    status: apiTalk.status,
    participants: apiTalk.participants.map((p) => ({
      id: p.id,
      name: p.name,
      role: p.role,
      consented: p.consented,
      recordingAgreed: !!p.recording_agreed_at,
    })),
    facilitator: {
      persona: apiTalk.facilitator.persona,
      interruptAuthority: apiTalk.facilitator.interrupt_authority,
      anonymousMode: apiTalk.facilitator.anonymous_mode ?? false,
      sentimentAnalysis: apiTalk.facilitator.sentiment_analysis ?? true,
      tensionAlerts: apiTalk.facilitator.tension_alerts ?? true,
      dialogueEquity: apiTalk.facilitator.dialogue_equity ?? true,
      directInquiry: apiTalk.facilitator.direct_inquiry,
      silenceDetection: apiTalk.facilitator.silence_detection,
    },
    createdAt: apiTalk.created_at,
    inviteToken: apiTalk.invite_token,
    botId: apiTalk.bot_id,
    clientId: apiTalk.client_id,
    viewerRole: apiTalk.viewer_role ?? undefined,
    rememberedBy: apiTalk.remembered_by ?? [],
  };
}

/**
 * Transform API talk summary (snake_case) to frontend summary (camelCase)
 */
function transformSummary(apiSummary: ApiTalkSummary): TalkSummary {
  return {
    talkId: apiSummary.talk_id,
    durationMinutes: apiSummary.duration_minutes,
    consensusSummary: apiSummary.consensus_summary,
    actionItems: apiSummary.action_items,
    balance: apiSummary.balance && {
      participantA: apiSummary.balance.participant_a,
      participantB: apiSummary.balance.participant_b,
      status: apiSummary.balance.status,
    },
    interventionCount: apiSummary.intervention_count,
    keyAgreements: apiSummary.key_agreements,
    fromTranscript: apiSummary.from_transcript,
    writing: apiSummary.writing,
    unheard: apiSummary.unheard,
  };
}

/**
 * Get partner info from participants
 */
function getPartnerInfo(participants: Talk['participants'], partnerName?: string) {
  const invitee = participants.find((p) => p.role === 'invitee');
  return {
    name: invitee?.name || partnerName || 'the other person',
    hasConsented: invitee?.consented || false,
  };
}

/**
 * Create default readiness items based on talk state
 */
function createReadinessItems(
  partnerName: string,
  partnerHasConsented: boolean,
  platform: string,
  meetingUrl: string | undefined,
  youAgreed: boolean,
  otherAgreed: boolean
): ReadinessItem[] {
  // Only what Diadi can actually check before the talk. The facilitator
  // joins the meeting when you start, so it isn't listed as ready here.
  const items: ReadinessItem[] = [
    {
      id: 'partner',
      label: partnerName,
      status: partnerHasConsented ? 'ready' : 'pending',
      detail: partnerHasConsented ? 'Accepted the invite' : "Hasn't accepted yet",
    },
    {
      id: 'recording',
      label: 'Recording',
      status: youAgreed && otherAgreed ? 'ready' : 'pending',
      detail: !youAgreed
        ? "You haven't agreed yet"
        : otherAgreed
          ? 'You both agreed'
          : `${partnerName} hasn't agreed yet`,
    },
  ];
  if (platform !== 'diadi') {
    items.push({
      id: 'meeting',
      label: 'Meeting link',
      status: meetingUrl ? 'ready' : 'pending',
      detail: meetingUrl ? 'Added' : 'Missing',
    });
  }
  return items;
}

// =============================================================================
// Sub-Components
// =============================================================================

/**
 * Loading skeleton
 */
function TalkDetailSkeleton() {
  return (
    <div className="page page-default space-y-4 animate-pulse">
      <div className="h-8 w-48 bg-muted rounded" />
      <div className="h-4 w-32 bg-muted rounded" />
      <div className="h-48 bg-muted rounded-card" />
      <div className="h-32 bg-muted rounded-card" />
    </div>
  );
}

/**
 * Error state
 */
function TalkDetailError({ message, onRetry }: { message: string; onRetry: () => void }) {
  return (
    <div className="flex flex-col items-center justify-center min-h-[400px] p-8 text-center">
      <div className="w-16 h-16 rounded-full bg-status-error/10 flex items-center justify-center mb-4">
        <ErrorIcon className="w-8 h-8 text-status-error" />
      </div>
      <h2 className="text-xl font-semibold mb-2">Error Loading Call</h2>
      <p className="text-muted-foreground mb-4 max-w-sm">{message}</p>
      <Button onClick={onRetry} variant="outline">
        Try Again
      </Button>
    </div>
  );
}

/**
 * Pre-talk view (waiting for partner or talk to start)
 */
function PreTalkView({
  talk,
  onStartTalk,
  isStarting,
  startError,
  onAgreed,
  recording,
  terms,
  stepIn,
}: {
  talk: Talk;
  recording?: ApiTalk['recording'];
  terms?: ApiTalk['recording_terms'];
  /** When Diadi may step in; none on calls set up before both were asked. */
  stepIn?: ApiTalk['step_in_view'];
  onStartTalk: () => void;
  onAgreed: () => void;
  isStarting: boolean;
  startError: string | null;
}) {
  const partner = getPartnerInfo(talk.participants, talk.partnerName);

  // Determine partner status for waiting room
  const partnerStatus: 'waiting' | 'joining' | 'ready' | 'joined' =
    !partner.hasConsented ? 'waiting' : talk.status === 'ready' ? 'ready' : 'joining';

  // Check if all conditions are met to start
  const canStart = talk.status === 'ready';

  // Create readiness items
  // The invited person can open this page too, once the call is on their account.
  const yourRole = talk.viewerRole ?? 'creator';
  const agreed = (yours: boolean) =>
    talk.participants.some((p) => (p.role === yourRole) === yours && p.recordingAgreed);
  const youAgreed = agreed(true);
  const youRemember = talk.rememberedBy?.includes(yourRole);
  const readinessItems = createReadinessItems(
    partner.name,
    partner.hasConsented,
    talk.platform,
    talk.meetingUrl,
    youAgreed,
    agreed(false)
  );
  // Until you have agreed, that comes first and the invite second. Then the
  // invite leads while it's left to send, and goes below Start once accepted.
  const steps = !youAgreed && !partner.hasConsented && yourRole === 'creator';
  const stepClass = 'font-serif text-xl font-semibold';
  const links = (
    <CallLinks
      key="links"
      partnerId={talk.partnerId}
      partnerName={partner.name}
      partnerAccepted={partner.hasConsented}
      inviteToken={yourRole === 'creator' ? talk.inviteToken : undefined}
      meetingUrl={talk.meetingUrl}
      platform={talk.platform}
      linkLine={terms?.link_line}
    />
  );

  return (
    <div className="page page-wide">
      <h1 className="font-serif text-3xl font-semibold md:text-4xl">Call prep</h1>
      <p className="mt-1 mb-6 text-muted-foreground">
        {talk.status === 'ready'
          ? `${partner.name} has accepted`
          : `Waiting for ${partner.name} to join`}
      </p>

      {startError && (
        <div className="mb-4 p-4 bg-destructive/10 border border-destructive/20 rounded-lg text-destructive text-sm">
          <strong>Error:</strong> {startError}
        </div>
      )}

      {/* On a laptop: starting the call stays in view beside getting ready for it. */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2 lg:items-start lg:gap-8">
        <div className={cn('min-w-0 space-y-6', youAgreed && 'lg:sticky lg:top-10')}>
        {steps && <h2 className={stepClass}>1. Agree to the recording</h2>}
        {!youAgreed && (
          <RecordingAgreement key="agree" talkId={talk.id} agreed={false} remembered={youRemember} onAgreed={onAgreed} terms={terms} />
        )}
        {steps && <h2 className={stepClass}>2. Send the invite</h2>}
        {!partner.hasConsented && links}
        {recording && yourRole === 'creator' && (
          <RecordingChoiceCard
            talkId={talk.id}
            value={recording}
            partnerName={partner.name}
            onChanged={onAgreed}
          />
        )}
        {stepIn && (
          <StepInCard
            talkId={talk.id}
            view={stepIn}
            partnerName={partner.name}
            onChanged={onAgreed}
          />
        )}
        <WaitingRoom
          partnerName={partner.name}
          partnerId={talk.partnerId}
          partnerStatus={partnerStatus}
          readinessItems={readinessItems}
          goal={talk.goal}
          onStartSession={canStart ? onStartTalk : undefined}
          isStarting={isStarting}
          className="min-w-0 max-w-none"
        />
        {partner.hasConsented && links}
        {youAgreed && (
          <RecordingAgreement talkId={talk.id} agreed remembered={youRemember} onAgreed={onAgreed} terms={terms} />
        )}
        </div>

        <div className="min-w-0 space-y-6">
          <TalkPrep talkId={talk.id} partnerName={partner.name} />
          <WhatsAppChat talkId={talk.id} />
        </div>
      </div>
    </div>
  );
}

/**
 * Post-talk summary view with full recap UI
 */
function PostTalkView({
  talk,
  summary,
  summaryLoading,
  summaryError,
  onRetryLoadSummary,
}: {
  talk: Talk;
  summary: TalkSummary | null;
  summaryLoading: boolean;
  summaryError: Error | null;
  onRetryLoadSummary: () => void;
}) {
  const router = useRouter();
  const partner = getPartnerInfo(talk.participants, talk.partnerName);

  // Format the ended date - use createdAt as proxy since we don't track ended_at
  const endedAt = talk.createdAt;

  // Handle share and download actions
  // Shares the recap's words. This page's address only opens for you, so it
  // isn't shared; your partner reads the recap through their invite link.
  const handleShare = useCallback(() => {
    const text = [
      `Call with ${partner.name}`,
      summary?.unheard && 'Written without hearing the call',
      summary?.consensusSummary,
      ...(summary?.keyAgreements ?? []).map((a) => `Agreed: ${a.title}`),
      summary?.fromTranscript && "AI wrote this from the call's transcript. It can be wrong.",
    ]
      .filter(Boolean)
      .join('\n');
    if (typeof navigator !== 'undefined' && navigator.share) {
      navigator.share({ title: `Call with ${partner.name}`, text }).catch(() => undefined);
    } else if (typeof navigator !== 'undefined' && navigator.clipboard) {
      navigator.clipboard.writeText(text).catch(() => undefined);
    }
  }, [partner.name, summary?.consensusSummary, summary?.keyAgreements, summary?.fromTranscript, summary?.unheard]);

  // The browser's print dialog also saves as PDF.
  const handleDownload = useCallback(() => {
    window.print();
  }, []);

  // Loading skeleton for lazy-loaded recap components
  const RecapSkeleton = () => (
    <div className="page page-wide space-y-6 animate-pulse">
      <div className="h-48 bg-muted rounded-card" />
      <div className="h-32 bg-muted rounded-card" />
      <div className="h-24 bg-muted rounded-card" />
      <div className="h-32 bg-muted rounded-card" />
    </div>
  );

  // Loading state for summary
  if (summaryLoading) {
    return (
      <Suspense fallback={<RecapSkeleton />}>
        <div className="page page-wide space-y-6">
          <SynthesisBoardSkeleton />
          <KeyAgreementsSkeleton />
          <ActionItemsSkeleton />
          <RatingPromptSkeleton />
        </div>
      </Suspense>
    );
  }

  // Error state for summary
  if (summaryError && !summary) {
    return (
      <div className="page page-default space-y-4">
        <h1 className="font-serif text-3xl font-semibold md:text-4xl">Call Complete</h1>
        <p className="text-muted-foreground mb-6">
          Your call with {partner.name} has ended.
        </p>

        <Card>
          <CardContent className="py-8 text-center">
            <div className="w-16 h-16 rounded-full bg-status-error/10 flex items-center justify-center mx-auto mb-4">
              <ErrorIcon className="w-8 h-8 text-status-error" />
            </div>
            <h3 className="text-lg font-semibold mb-2">Couldn&apos;t load summary</h3>
            <p className="text-muted-foreground mb-4 max-w-sm mx-auto">
              {summaryError.message || 'Failed to load call summary'}
            </p>
            <Button onClick={onRetryLoadSummary} variant="outline">
              Try Again
            </Button>
          </CardContent>
        </Card>

        <AfterTalk talkId={talk.id} partnerName={partner.name} rememberedBy={talk.rememberedBy ?? []} />

        <Button
          variant="outline"
          className="w-full"
          onClick={() => router.push('/hub')}
        >
          Back to Home
        </Button>
      </div>
    );
  }

  // No summary available yet (fallback view)
  if (!summary) {
    return (
      <div className="page page-default space-y-4">
        <h1 className="font-serif text-3xl font-semibold md:text-4xl">Call Complete</h1>
        <p className="text-muted-foreground mb-6">
          Your call with {partner.name} has ended.
        </p>

        <Card>
          <CardHeader>
            <CardTitle>Call Summary</CardTitle>
            <CardDescription>
              Planned for {talk.durationMinutes} minutes
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            <div>
              <h3 className="text-sm font-medium mb-1">Goal</h3>
              <p className="text-sm text-muted-foreground italic">&ldquo;{talk.goal}&rdquo;</p>
            </div>

            <div className="p-4 bg-muted/50 rounded-lg text-center text-sm text-muted-foreground">
              Summary is being generated...
            </div>
          </CardContent>
        </Card>

        <AfterTalk talkId={talk.id} partnerName={partner.name} rememberedBy={talk.rememberedBy ?? []} />

        <Button
          variant="outline"
          className="w-full"
          onClick={() => router.push('/hub')}
        >
          Back to Home
        </Button>
      </div>
    );
  }

  const hasAgreements = summary.keyAgreements.length > 0;
  const hasActions = summary.actionItems.length > 0;
  const hasLists = hasAgreements || hasActions;

  // Full recap view with summary - wrap in Suspense for lazy-loaded components
  return (
    <Suspense fallback={<RecapSkeleton />}>
      <div className="page page-wide space-y-6">
        {/* Synthesis Board - Main summary section */}
        <SynthesisBoard
          summary={summary}
          sessionTitle={talk.title || `Call with ${partner.name}`}
          endedAt={endedAt}
          onBack={() => router.push('/hub')}
          onShare={handleShare}
          onDownload={handleDownload}
        />
        <SummaryNote writing={summary.writing} fromTranscript={summary.fromTranscript} />

        {/* On a laptop: what was agreed on the left, what happens next on the right. */}
        {/* With nothing from the summary, what happens next stands alone. */}
        <div
          className={cn(
            hasLists
              ? 'grid gap-6 lg:grid-cols-2 lg:items-start lg:gap-8'
              : 'mx-auto w-full max-w-2xl'
          )}
        >
          {hasLists && (
            <div className="min-w-0 space-y-6 lg:sticky lg:top-10">
              {summary.unheard && <UnheardLabel />}

              {/* Key Agreements Section */}
              {hasAgreements && <KeyAgreements agreements={summary.keyAgreements} />}

              {/* Action Items Section */}
              {hasActions && (
                <Card>
                  <CardContent className="pt-6">
                    <ActionItems items={summary.actionItems} />
                  </CardContent>
                </Card>
              )}
            </div>
          )}

          {/* Follow-ups, check-in and "Remember our talks": feed the Partners page */}
          <div className="min-w-0 space-y-6">
            <AfterTalk talkId={talk.id} partnerName={partner.name} rememberedBy={talk.rememberedBy ?? []} />
          </div>
        </div>

        {/* Back to Home button */}
        <div className="mx-auto max-w-sm pt-4">
          <Button
            variant="outline"
            className="w-full"
            onClick={() => router.push('/hub')}
          >
            Back to Home
          </Button>
        </div>
      </div>
    </Suspense>
  );
}

/**
 * Archived talk view
 */
function ArchivedTalkView() {
  const router = useRouter();

  return (
    <div className="flex flex-col items-center justify-center min-h-[400px] p-8 text-center">
      <div className="w-16 h-16 rounded-full bg-muted/50 flex items-center justify-center mb-4">
        <ArchiveIcon className="w-8 h-8 text-muted-foreground" />
      </div>
      <h2 className="text-xl font-semibold mb-2">Call Archived</h2>
      <p className="text-muted-foreground mb-4 max-w-sm">
        This call has been archived and is no longer accessible.
      </p>
      <Button onClick={() => router.push('/hub')} variant="outline">
        Back to Home
      </Button>
    </div>
  );
}

// =============================================================================
// Icons
// =============================================================================

function ErrorIcon({ className }: { className?: string }) {
  return (
    <svg className={className} viewBox="0 0 24 24" fill="none" xmlns="http://www.w3.org/2000/svg">
      <circle cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="2" />
      <path d="M12 8v4m0 4h.01" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
    </svg>
  );
}

function ArchiveIcon({ className }: { className?: string }) {
  return (
    <svg className={className} viewBox="0 0 24 24" fill="none" xmlns="http://www.w3.org/2000/svg">
      <path
        d="M21 8v13H3V8M1 3h22v5H1V3zm9 9h4"
        stroke="currentColor"
        strokeWidth="2"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}

// =============================================================================
// Main Component
// =============================================================================

export default function TalkDetailPage() {
  const params = useParams();
  const router = useRouter();
  const talkId = params.id as string;
  const [isStarting, setIsStarting] = useState(false);
  const [startError, setStartError] = useState<string | null>(null);

  // Fetch talk data
  const queryClient = useQueryClient();
  const {
    data: apiTalk,
    isLoading,
    error,
    refetch,
  } = useQuery({
    queryKey: ['talk', talkId],
    queryFn: () => getTalk(talkId),
    enabled: !!talkId,
    // Another page (the live view) may have cached an older status.
    refetchOnMount: 'always',
    // Only poll while talk is in a non-terminal state
    // Stop polling once ended/archived to prevent flickering
    refetchInterval: (query) => {
      const status = query.state.data?.status;
      if (status === 'ended' || status === 'archived') {
        return false; // Stop polling
      }
      return 5000; // Continue polling every 5 seconds
    },
  });

  const talk = apiTalk ? transformTalk(apiTalk) : null;

  // Fetch talk summary (only when talk is ended)
  const {
    data: apiSummary,
    isLoading: summaryLoading,
    error: summaryError,
    refetch: refetchSummary,
  } = useCallSummary(talkId, !!talkId && talk?.status === 'ended');

  const summary = apiSummary ? transformSummary(apiSummary) : null;

  // Redirect to live view if talk is active
  useEffect(() => {
    if (talk?.status === 'in_progress' || talk?.status === 'paused') {
      router.push(`/talks/${talkId}/live`);
    }
  }, [talk?.status, talkId, router]);

  // Start talk handler
  const handleStartTalk = async () => {
    if (!talk) return;

    setIsStarting(true);
    setStartError(null);
    try {
      await startTalk(
        talkId,
        { meeting_url: talk.meetingUrl || undefined }
      );
      await queryClient.invalidateQueries({ queryKey: ['talk', talkId] });
      // Redirect to live view
      router.push(`/talks/${talkId}/live`);
    } catch (err) {
      console.error('[TalkDetail] Failed to start call:', err);
      const errorMessage = err instanceof Error ? err.message : 'Failed to start call';
      setStartError(errorMessage);
      setIsStarting(false);
    }
  };

  // Retry loading summary handler
  const handleRetryLoadSummary = useCallback(() => {
    refetchSummary();
  }, [refetchSummary]);

  // Loading state
  if (isLoading) {
    return <TalkDetailSkeleton />;
  }

  // Error state
  if (error) {
    return (
      <TalkDetailError
        message={error instanceof Error ? error.message : 'Failed to load call'}
        onRetry={() => refetch()}
      />
    );
  }

  // Talk not found
  if (!talk) {
    return (
      <TalkDetailError
        message="Call not found"
        onRetry={() => refetch()}
      />
    );
  }

  // Render based on talk status
  const statusViews: Record<TalkStatus, JSX.Element> = {
    draft: <PreTalkView talk={talk} recording={apiTalk?.recording} terms={apiTalk?.recording_terms} stepIn={apiTalk?.step_in_view} onStartTalk={handleStartTalk} isStarting={isStarting} startError={startError} onAgreed={() => refetch()} />,
    pending_consent: <PreTalkView talk={talk} recording={apiTalk?.recording} terms={apiTalk?.recording_terms} stepIn={apiTalk?.step_in_view} onStartTalk={handleStartTalk} isStarting={isStarting} startError={startError} onAgreed={() => refetch()} />,
    ready: <PreTalkView talk={talk} recording={apiTalk?.recording} terms={apiTalk?.recording_terms} stepIn={apiTalk?.step_in_view} onStartTalk={handleStartTalk} isStarting={isStarting} startError={startError} onAgreed={() => refetch()} />,
    in_progress: <TalkDetailSkeleton />, // Will redirect via useEffect
    paused: <TalkDetailSkeleton />, // Will redirect via useEffect
    ended: (
      <PostTalkView
        talk={talk}
        summary={summary}
        summaryLoading={summaryLoading}
        summaryError={summaryError instanceof Error ? summaryError : summaryError ? new Error('Failed to load summary') : null}
        onRetryLoadSummary={handleRetryLoadSummary}
      />
    ),
    archived: <ArchivedTalkView />,
  };

  return statusViews[talk.status];
}
