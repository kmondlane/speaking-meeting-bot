/**
 * Live Facilitation Room Page
 *
 * The main page for active talks with AI facilitation.
 * Integrates WebSocket for real-time updates and displays:
 * - Talk balance indicator
 * - Talk timer
 * - AI status indicator
 * - Goal snippet
 * - Talk controls (end talk, kill switch)
 */

'use client';

import { useEffect, useCallback, useMemo, useState } from 'react';
import { useParams, useRouter } from 'next/navigation';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { getTalk, endTalk, pauseTalk, resumeTalk, logError } from '@/lib/api';
import { useTalkEvents } from '@/hooks/use-talk-events';
import { useTalkStore } from '@/stores/talk-store';
import { useInterventionStore } from '@/stores/intervention-store';
import { InterventionOverlay } from '@/components/intervention/intervention-overlay';
import { SafetyFold } from '@/components/safety/safety-help';
import {
  TalkBalance,
  TalkTimer,
  AIStatusIndicator,
  GoalSnippet,
} from '@/components/live';
import {
  TalkErrorFallback,
  WebSocketDisconnectFallback,
  ConnectionStatusBanner,
} from '@/components/error';
import { Button } from '@/components/ui/button';
import { cn } from '@/lib/utils';
import type { Talk as ApiTalk } from '@/lib/api/types';
import type { Talk, TalkBalanceMetrics } from '@/types/talk';
import type {
  BalanceUpdateData,
  TimeRemainingData,
  AIStatusData,
  GoalDriftData,
  TalkStateData,
  ToneUpdateData,
} from '@/types/events';
import type { Intervention } from '@/types/intervention';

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
  };
}

/**
 * Get partner name from participants (the one who is not the creator)
 */
function getPartnerName(participants: Talk['participants']): string {
  const invitee = participants.find((p) => p.role === 'invitee');
  return invitee?.name || 'the other person';
}

// =============================================================================
// Sub-Components
// =============================================================================

/**
 * Loading skeleton for the live talk page
 */
function LiveTalkSkeleton() {
  return (
    <div className="flex flex-col h-full animate-pulse">
      {/* Header skeleton */}
      <div className="p-4 border-b border-border">
        <div className="h-6 w-32 bg-muted rounded" />
        <div className="h-4 w-48 bg-muted rounded mt-2" />
      </div>

      {/* Main content skeleton */}
      <div className="flex-1 p-4 space-y-4">
        <div className="h-20 bg-muted rounded-card" />
        <div className="h-16 bg-muted rounded-card" />
        <div className="h-32 bg-muted rounded-card" />
      </div>

      {/* Footer skeleton */}
      <div className="p-4 border-t border-border">
        <div className="h-12 bg-muted rounded-button" />
      </div>
    </div>
  );
}

/**
 * Error state display - uses TalkErrorFallback for consistent error UI
 */
function LiveTalkError({
  error,
  talkId,
  onRetry
}: {
  error: Error;
  talkId: string;
  onRetry: () => void;
}) {
  // Log the error for debugging
  useEffect(() => {
    logError(error, { talkId, component: 'LiveTalkPage' });
  }, [error, talkId]);

  return (
    <TalkErrorFallback
      error={error}
      talkId={talkId}
      onRetry={onRetry}
    />
  );
}

/** Plain words for why the live screen can't open, by talk status. */
function notActiveTitle(status: string): string {
  if (status === 'ended' || status === 'archived') return 'This call has ended';
  return "This call hasn't started";
}

function notActiveText(status: string): string {
  switch (status) {
    case 'ended':
    case 'archived':
      return 'You can read the summary from the call page.';
    case 'pending_consent':
      return "They haven't accepted the invite yet.";
    case 'ready':
      return 'Start it from the call page when you are both ready.';
    case 'draft':
      return "The call setup isn't finished yet.";
    default:
      return "The live screen opens once the call starts.";
  }
}

/**
 * Talk not found / invalid state
 */
function TalkNotActive({ status }: { status: string }) {
  const router = useRouter();

  return (
    <div className="flex flex-col items-center justify-center h-full p-8 text-center">
      <div className="w-16 h-16 rounded-full bg-muted/50 flex items-center justify-center mb-4">
        <InfoIcon className="w-8 h-8 text-muted-foreground" />
      </div>
      <h2 className="text-xl font-semibold mb-2">{notActiveTitle(status)}</h2>
      <p className="text-muted-foreground mb-4 max-w-sm">{notActiveText(status)}</p>
      <Button onClick={() => router.push('/hub')} variant="outline">
        Back to Home
      </Button>
    </div>
  );
}

// ConnectionBanner is now imported from @/components/error

/**
 * Talk header with partner info and status
 */
function TalkHeader({
  partnerName,
  aiStatus,
  facilitatorPaused,
}: {
  partnerName: string;
  aiStatus: string;
  facilitatorPaused: boolean;
}) {
  return (
    <div className="flex flex-col items-center gap-3 text-center">
      <AIStatusIndicator
        status={facilitatorPaused ? 'paused' : (aiStatus as 'idle' | 'listening' | 'preparing' | 'intervening' | 'paused')}
        compact
      />
      <h1 className="font-serif text-2xl sm:text-3xl font-semibold text-white">Call with {partnerName}</h1>
      <p
        className={cn(
          'rounded-full px-3 py-1 text-xs font-semibold uppercase tracking-widest',
          facilitatorPaused ? 'bg-amber-500/15 text-amber-300' : 'bg-emerald-500/15 text-emerald-300'
        )}
      >
        {facilitatorPaused ? 'Diadi is paused' : 'Diadi is listening'}
      </p>
    </div>
  );
}

const TONE_TEXT: Record<ToneUpdateData['label'], string> = {
  calm: 'Calm',
  warming: 'Warming up',
  tense: 'Tense',
};

/**
 * Room tone from the facilitator's tension reading
 */
function RoomTone({ tone }: { tone: ToneUpdateData | null }) {
  const level = tone ? Math.max(0, Math.min(1, tone.level)) : 0;
  return (
    <div className="space-y-2" data-testid="room-tone">
      <div className="flex items-center justify-between text-xs">
        <span className="font-medium text-foreground">Room tone</span>
        <span
          className={cn(
            'px-2 py-0.5 rounded-full text-xs font-medium uppercase tracking-wider',
            !tone && 'bg-muted text-muted-foreground',
            tone?.label === 'calm' && 'bg-status-active/10 text-status-active',
            tone?.label === 'warming' && 'bg-status-warning/10 text-status-warning',
            tone?.label === 'tense' && 'bg-status-error/10 text-status-error'
          )}
        >
          {tone ? TONE_TEXT[tone.label] : 'Listening'}
        </span>
      </div>
      <div
        className="relative h-2 w-full overflow-hidden rounded-full bg-muted"
        role="meter"
        aria-label="Room tension"
        aria-valuenow={Math.round(level * 100)}
        aria-valuemin={0}
        aria-valuemax={100}
      >
        <div
          className={cn(
            'absolute left-0 top-0 h-full transition-all duration-500 ease-out',
            level >= 0.7 ? 'bg-status-error' : level >= 0.35 ? 'bg-status-warning' : 'bg-status-active'
          )}
          style={{ width: `${Math.round(level * 100)}%` }}
        />
      </div>
    </div>
  );
}

/**
 * Main metrics panel showing balance, timer, and goal
 */
function MetricsPanel({
  balance,
  timeRemaining,
  elapsedSeconds,
  durationMinutes,
  goal,
  isOnGoal,
  goalDriftSeconds,
  onTick,
  tone,
  showBalance,
  showTone,
  anonymous,
}: {
  tone: ToneUpdateData | null;
  showBalance: boolean;
  showTone: boolean;
  anonymous: boolean;
  balance: TalkBalanceMetrics | null;
  timeRemaining: TimeRemainingData | null;
  elapsedSeconds: number;
  durationMinutes: number;
  goal: string;
  isOnGoal: boolean;
  goalDriftSeconds: number;
  onTick: () => void;
}) {
  return (
    <div className="space-y-4">
      {anonymous && (
        <p className="text-center text-xs text-white/60" data-testid="anonymous-note">
          Your names aren&apos;t used. Diadi calls you Person A and Person B.
        </p>
      )}

      {/* Goal, where the video would be: Diadi has no video, the call is in the meeting app. */}
      <GoalSnippet goal={goal} isOnGoal={isOnGoal} driftDurationSeconds={goalDriftSeconds} />

      <div className="grid gap-4 sm:grid-cols-2">
        <div className="rounded-3xl bg-white/[0.06] p-4">
          <TalkTimer
            timeRemaining={timeRemaining}
            elapsedSeconds={elapsedSeconds}
            durationMinutes={durationMinutes}
            onTick={onTick}
            isActive
            className="w-full"
          />
        </div>
        {showTone && (
          <div className="rounded-3xl bg-white/[0.06] p-4">
            <RoomTone tone={tone} />
          </div>
        )}
      </div>

      {/* Talk Balance */}
      {showBalance && (
        <div className="rounded-3xl bg-white/[0.06] p-4">
          <TalkBalance balance={balance} />
        </div>
      )}
    </div>
  );
}

/**
 * Talk controls footer
 */
function TalkControls({
  onEndTalk,
  onPauseFacilitator,
  facilitatorPaused,
  isEnding,
  isPausing,
  resumeRequestedBy = [],
  pausedBy = null,
  partnerName = 'the other person',
  meetingUrl,
}: {
  meetingUrl?: string | null;
  onEndTalk: () => void;
  onPauseFacilitator: () => void;
  facilitatorPaused: boolean;
  isEnding: boolean;
  isPausing: boolean;
  resumeRequestedBy?: string[];
  pausedBy?: string | null;
  partnerName?: string;
}) {
  const [confirmingPause, setConfirmingPause] = useState(false);
  // The facilitator returns only when both have asked (PRD 7.6).
  const iAsked = facilitatorPaused && resumeRequestedBy.includes('creator');
  const theyAsked = facilitatorPaused && resumeRequestedBy.includes('invitee');
  const pausedNote = !facilitatorPaused
    ? null
    : iAsked
      ? `Waiting for ${partnerName} to agree to bring the facilitator back.`
      : theyAsked
        ? `${partnerName} wants to bring the facilitator back.`
        : pausedBy === 'invitee'
          ? `${partnerName} paused the facilitator. It comes back when you both agree.`
          : 'The facilitator is paused. It comes back when you both agree.';
  return (
    <div className="px-4 pb-2 pt-2 md:pb-[max(1rem,env(safe-area-inset-bottom))]">
      {pausedNote && (
        <p className="mb-2 text-center text-xs text-white/70" role="status">
          {pausedNote}
        </p>
      )}
      <div className="mx-auto flex w-full max-w-md items-stretch gap-1 rounded-[1.75rem] border border-white/10 bg-neutral-900/90 p-1.5 shadow-2xl backdrop-blur sm:w-fit sm:max-w-full sm:items-center sm:gap-2 sm:rounded-full sm:p-2">
        {/* Pause / resume. Pausing asks first, like the design's kill switch; bringing it back needs you both. */}
        <button
          type="button"
          onClick={facilitatorPaused ? onPauseFacilitator : () => setConfirmingPause(true)}
          disabled={isPausing || iAsked}
          className={cn(
            'flex min-h-14 flex-1 flex-col items-center justify-center gap-1 rounded-[1.25rem] px-2 text-center text-xs font-medium leading-tight transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-white/70 disabled:opacity-60 sm:min-h-12 sm:flex-none sm:flex-row sm:gap-2 sm:rounded-full sm:px-4 sm:text-sm',
            facilitatorPaused && !iAsked ? 'bg-white text-neutral-900 hover:bg-white/90' : 'text-white hover:bg-white/10'
          )}
        >
          {isPausing ? (
            <LoadingSpinner className="w-4 h-4" />
          ) : facilitatorPaused ? (
            <PlayIcon className="w-4 h-4" />
          ) : (
            <PauseIcon className="w-4 h-4" />
          )}
          {!facilitatorPaused
            ? 'Pause Diadi'
            : iAsked
              ? 'Waiting for agreement'
              : theyAsked
                ? 'Agree to Resume'
                : 'Resume Diadi'}
        </button>
        {meetingUrl && (
          <a
            href={meetingUrl}
            target="_blank"
            rel="noopener noreferrer"
            className="flex min-h-14 flex-1 flex-col items-center justify-center gap-1 rounded-[1.25rem] px-2 text-center text-xs font-medium leading-tight text-white hover:bg-white/10 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-white/70 sm:min-h-12 sm:flex-none sm:flex-row sm:gap-2 sm:rounded-full sm:px-4 sm:text-sm"
          >
            <ExternalLinkIcon className="w-4 h-4" />
            Open the call
          </a>
        )}
        <span className="hidden h-8 w-px bg-white/15 sm:block" aria-hidden="true" />
        <button
          type="button"
          onClick={onEndTalk}
          disabled={isEnding}
          className="flex min-h-14 flex-1 flex-col items-center justify-center gap-1 rounded-[1.25rem] bg-red-600 px-2 text-center text-xs font-semibold leading-tight text-white shadow-lg shadow-red-600/30 hover:bg-red-700 sm:min-h-12 sm:flex-none sm:flex-row sm:gap-2 sm:rounded-full sm:px-5 sm:text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-white/70 disabled:opacity-60"
        >
          {isEnding ? <LoadingSpinner className="w-4 h-4" /> : <PhoneOffIcon className="w-4 h-4" />}
          End Call
        </button>
      </div>

      {confirmingPause && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4 backdrop-blur-sm"
          role="alertdialog"
          aria-modal="true"
          aria-labelledby="pause-ai-title"
          aria-describedby="pause-ai-text"
        >
          <div className="w-full max-w-sm rounded-[2rem] bg-[#c5d3c8] p-8 text-center text-[#16211a] shadow-2xl">
            <span className="mx-auto flex h-16 w-16 items-center justify-center rounded-full bg-white/50">
              <PauseIcon className="h-6 w-6" />
            </span>
            <h2 id="pause-ai-title" className="mt-4 font-serif text-2xl font-bold uppercase tracking-wide">
              Pause the facilitator?
            </h2>
            <p id="pause-ai-text" className="mt-2 text-sm text-[#16211a]/75">
              It won&apos;t speak or show notes, unless something said just before sounded unsafe.
              It listens only for its name, and comes back when you and {partnerName} both agree,
              here or by saying &ldquo;Diadi, I&apos;m ready&rdquo;.
            </p>
            <div className="mt-6 grid grid-cols-2 gap-3">
              <button
                type="button"
                autoFocus
                onClick={() => setConfirmingPause(false)}
                className="min-h-12 rounded-2xl bg-white/60 font-medium hover:bg-white/80 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-neutral-900"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={() => {
                  setConfirmingPause(false);
                  onPauseFacilitator();
                }}
                className="min-h-12 rounded-2xl bg-neutral-900 font-medium text-white hover:bg-neutral-800 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-neutral-900"
              >
                Pause it
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

// =============================================================================
// Icons
// =============================================================================

function InfoIcon({ className }: { className?: string }) {
  return (
    <svg className={className} viewBox="0 0 24 24" fill="none" xmlns="http://www.w3.org/2000/svg">
      <circle cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="2" />
      <path d="M12 16v-4m0-4h.01" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
    </svg>
  );
}

function ExternalLinkIcon({ className }: { className?: string }) {
  return (
    <svg className={className} viewBox="0 0 24 24" fill="none" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
      <path d="M14 4h6v6M20 4l-9 9M18 14v5a1 1 0 01-1 1H5a1 1 0 01-1-1V7a1 1 0 011-1h5" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

function PauseIcon({ className }: { className?: string }) {
  return (
    <svg className={className} viewBox="0 0 24 24" fill="none" xmlns="http://www.w3.org/2000/svg">
      <rect x="6" y="4" width="4" height="16" rx="1" fill="currentColor" />
      <rect x="14" y="4" width="4" height="16" rx="1" fill="currentColor" />
    </svg>
  );
}

function PlayIcon({ className }: { className?: string }) {
  return (
    <svg className={className} viewBox="0 0 24 24" fill="none" xmlns="http://www.w3.org/2000/svg">
      <path d="M8 5v14l11-7L8 5z" fill="currentColor" />
    </svg>
  );
}

function PhoneOffIcon({ className }: { className?: string }) {
  return (
    <svg className={className} viewBox="0 0 24 24" fill="none" xmlns="http://www.w3.org/2000/svg">
      <path
        d="M10.68 13.31a16.8 16.8 0 01-3.25-3.25l1.87-1.87a1 1 0 00.29-.92 11.26 11.26 0 01-.36-2.77 1 1 0 00-1-1H4.5a1 1 0 00-1 1 17 17 0 0017 17 1 1 0 001-1v-3.73a1 1 0 00-1-1 11.26 11.26 0 01-2.77-.36 1 1 0 00-.92.29l-1.87 1.87"
        stroke="currentColor"
        strokeWidth="2"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      <path d="M3 3l18 18" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
    </svg>
  );
}

function LoadingSpinner({ className }: { className?: string }) {
  return (
    <svg className={cn('animate-spin', className)} viewBox="0 0 24 24" fill="none">
      <circle cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="2" opacity="0.25" />
      <path
        d="M12 2a10 10 0 019.17 6"
        stroke="currentColor"
        strokeWidth="2"
        strokeLinecap="round"
      />
    </svg>
  );
}

// =============================================================================
// Main Component
// =============================================================================

export default function LiveTalkPage() {
  const params = useParams();
  const router = useRouter();
  const talkId = params.id as string;

  // ---------------------------------------------------------------------
  // Talk Store
  // ---------------------------------------------------------------------
  const {
    talk,
    balance,
    aiStatus,
    timeRemaining,
    elapsedSeconds,
    isOnGoal,
    goalDriftSeconds,
    facilitatorPaused,
    isEnding,
    isPausing,
    initTalk,
    clearTalk,
    setConnected,
    setConnectionError,
    setBalance,
    setAIStatus,
    setTimeRemaining,
    incrementElapsed,
    setGoalDrift,
    setFacilitatorPaused,
    setEnding,
    setPausing,
    updateTalk,
    updateParticipants,
  } = useTalkStore();

  // Intervention Store
  const { push: pushIntervention, close: closeIntervention } = useInterventionStore();

  // ---------------------------------------------------------------------
  // Fetch Talk Data
  // ---------------------------------------------------------------------
  const {
    data: apiTalk,
    isLoading,
    error,
    refetch,
  } = useQuery({
    queryKey: ['talk', talkId],
    queryFn: () => getTalk(talkId),
    enabled: !!talkId,
    // The detail page may have cached "ready" just before the talk started.
    refetchOnMount: 'always',
    refetchInterval: false,
  });
  const queryClient = useQueryClient();

  // Transform and initialize talk in store
  useEffect(() => {
    if (apiTalk) {
      const transformed = transformTalk(apiTalk);
      initTalk(talkId, transformed);
    }

    return () => {
      clearTalk();
    };
  }, [apiTalk, talkId, initTalk, clearTalk]);

  // Live events go to both people, so they carry the names the call was made
  // with. The call you fetched has your own name for the other person.
  const other = apiTalk?.participants.find((p) => p.role === 'invitee');
  const otherId = other?.id;
  const otherName = other?.name;
  const anonymous = apiTalk?.facilitator?.anonymous_mode ?? false;

  // ---------------------------------------------------------------------
  // WebSocket Event Handlers
  // ---------------------------------------------------------------------
  const handleBalanceUpdate = useCallback(
    (data: BalanceUpdateData) => {
      const named = (side: BalanceUpdateData['participantA']) =>
        side && otherName && !anonymous && side.id === otherId
          ? { ...side, name: otherName }
          : side;
      setBalance({
        participantA: named(data.participantA),
        participantB: named(data.participantB),
        status: data.status,
      });
    },
    [setBalance, otherId, otherName, anonymous]
  );

  const [tone, setTone] = useState<ToneUpdateData | null>(null);
  const [pausedBy, setPausedBy] = useState<string | null>(null);
  const [resumeRequestedBy, setResumeRequestedBy] = useState<string[]>([]);
  const handleToneUpdate = useCallback((data: ToneUpdateData) => {
    setTone(data);
  }, []);

  const handleTimeRemaining = useCallback(
    (data: TimeRemainingData) => {
      setTimeRemaining(data);
    },
    [setTimeRemaining]
  );

  const handleAIStatus = useCallback(
    (data: AIStatusData) => {
      setAIStatus(data.status);
    },
    [setAIStatus]
  );

  const handleGoalDrift = useCallback(
    (data: GoalDriftData) => {
      setGoalDrift(data);
    },
    [setGoalDrift]
  );

  const handleTalkState = useCallback(
    (data: TalkStateData) => {
      updateTalk({ status: data.status });
      if (typeof data.facilitatorPaused === "boolean") {
        setFacilitatorPaused(data.facilitatorPaused);
      }
      if (data.status !== 'paused' || data.pausedBy !== undefined) {
        setPausedBy(data.status === 'paused' ? data.pausedBy ?? null : null);
      }
      if (data.status !== 'paused' || data.resumeRequestedBy) {
        setResumeRequestedBy(data.status === 'paused' ? data.resumeRequestedBy ?? [] : []);
      }
      if (data.aiStatus) {
        setAIStatus(data.aiStatus);
      }
      if (data.durationMinutes) {
        updateTalk({ durationMinutes: data.durationMinutes });
      }
      if (data.participants) {
        updateParticipants(
          data.participants.map((p) =>
            otherName && p.id === otherId ? { ...p, name: otherName } : p
          )
        );
      }

      // If talk ended, redirect to summary
      if (data.status === 'ended') {
        router.push(`/talks/${talkId}`);
      }
    },
    [updateTalk, updateParticipants, setFacilitatorPaused, setAIStatus, router, talkId, otherId, otherName]
  );

  const handleIntervention = useCallback(
    (data: Intervention) => {
      // The server sends snake_case fields.
      const raw = data as Intervention & { target_participant?: string; created_at?: string };
      pushIntervention({
        ...data,
        targetParticipant: data.targetParticipant ?? raw.target_participant,
        createdAt: data.createdAt ?? raw.created_at ?? new Date().toISOString(),
      });
    },
    [pushIntervention]
  );

  // Answered by voice ("Diadi, got it"): close the same card here.
  const handleInterventionClosed = useCallback(
    (data: { interventionId: string }) => closeIntervention(data.interventionId),
    [closeIntervention]
  );

  const handleConnect = useCallback(() => {
    setConnected(true);
    setConnectionError(null);
  }, [setConnected, setConnectionError]);

  const handleDisconnect = useCallback(
    (reason?: string) => {
      setConnected(false);
      if (reason) {
        setConnectionError(reason);
      }
    },
    [setConnected, setConnectionError]
  );

  // Memoize handlers to prevent reconnection loops
  const handlers = useMemo(
    () => ({
      onBalanceUpdate: handleBalanceUpdate,
      onToneUpdate: handleToneUpdate,
      onTimeRemaining: handleTimeRemaining,
      onAIStatus: handleAIStatus,
      onGoalDrift: handleGoalDrift,
      onTalkState: handleTalkState,
      onIntervention: handleIntervention,
      onInterventionClosed: handleInterventionClosed,
      onEscalation: handleIntervention,
      onConnect: handleConnect,
      onDisconnect: handleDisconnect,
    }),
    [
      handleBalanceUpdate,
      handleToneUpdate,
      handleTimeRemaining,
      handleAIStatus,
      handleGoalDrift,
      handleTalkState,
      handleIntervention,
      handleInterventionClosed,
      handleConnect,
      handleDisconnect,
    ]
  );

  // ---------------------------------------------------------------------
  // WebSocket Connection
  // ---------------------------------------------------------------------
  const {
    connectionState,
    reconnectCount,
    connect: reconnectEvents,
    acknowledgeIntervention,
  } = useTalkEvents(
    talk?.status === 'in_progress' || talk?.status === 'paused' ? talkId : null,
    { handlers, autoConnect: true }
  );

  // ---------------------------------------------------------------------
  // Talk Actions
  // ---------------------------------------------------------------------
  const handleEndTalk = useCallback(async () => {
    if (!talkId) return;

    setEnding(true);
    try {
      await endTalk(talkId);
      await queryClient.invalidateQueries({ queryKey: ['talk', talkId] });
      router.push(`/talks/${talkId}`);
    } catch (err) {
      console.error('Failed to end call:', err);
      setEnding(false);
    }
  }, [talkId, setEnding, router, queryClient]);

  const handlePauseFacilitator = useCallback(async () => {
    if (!talkId) return;
    setPausing(true);
    try {
      const response = facilitatorPaused
        ? await resumeTalk(talkId)
        : await pauseTalk(talkId);
      const paused = response.status === "paused";
      setFacilitatorPaused(paused);
      setResumeRequestedBy(paused ? response.resume_requested_by ?? [] : []);
      if (!facilitatorPaused) setPausedBy(paused ? 'creator' : null);
      updateTalk({ status: response.status as Talk["status"] });
    } catch (err) {
      console.error("Failed to toggle facilitation:", err);
    } finally {
      setPausing(false);
    }
  }, [talkId, facilitatorPaused, setPausing, setFacilitatorPaused, updateTalk]);

  const handleTakeBreak = useCallback(async () => {
    if (!talkId || facilitatorPaused) return;
    try {
      // The live connection brings the paused state back.
      await pauseTalk(talkId, undefined, true);
    } catch (err) {
      console.error("Failed to take a break:", err);
    }
  }, [talkId, facilitatorPaused]);

  // ---------------------------------------------------------------------
  // Render
  // ---------------------------------------------------------------------

  // Loading state
  if (isLoading) {
    return <LiveTalkSkeleton />;
  }

  // Error state
  if (error) {
    const errorObj = error instanceof Error ? error : new Error('Failed to load call');
    return (
      <LiveTalkError
        error={errorObj}
        talkId={talkId}
        onRetry={() => refetch()}
      />
    );
  }

  // Talk not found
  if (!talk) {
    return <LiveTalkSkeleton />;
  }

  // Talk not active
  if (talk.status !== 'in_progress' && talk.status !== 'paused') {
    return <TalkNotActive status={talk.status} />;
  }

  const partnerName = getPartnerName(talk.participants);

  return (
    <WebSocketDisconnectFallback
      connectionState={connectionState}
      reconnectCount={reconnectCount}
      maxReconnectAttempts={5}
      onReconnect={() => {
        // Refresh the talk and open the live connection again. A refetch alone
        // leaves the talk id unchanged, so it wouldn't reconnect.
        refetch();
        reconnectEvents();
      }}
      onReturnToHub={() => router.push('/hub')}
    >
    <div className="dark live-room flex h-full flex-col bg-[#0e1012] text-white md:h-screen">
      {/* Connection Status Banner */}
      <ConnectionStatusBanner connectionState={connectionState} reconnectCount={reconnectCount} />

      <div className="flex-1 overflow-y-auto">
        <div className="mx-auto flex w-full max-w-2xl flex-col gap-5 p-4 sm:p-6 md:min-h-full md:justify-center">
          {/* The room: no video tiles, the call itself is in the meeting app. */}
          <section
            aria-label="The room"
            className="rounded-[2rem] bg-gradient-to-b from-white/[0.09] to-white/[0.02] p-5 sm:p-8 ring-1 ring-white/10"
          >
            <TalkHeader
              partnerName={partnerName}
              aiStatus={aiStatus}
              facilitatorPaused={facilitatorPaused}
            />
            <div className="mt-6">
              <MetricsPanel
                balance={balance}
                timeRemaining={timeRemaining}
                elapsedSeconds={elapsedSeconds}
                durationMinutes={talk.durationMinutes}
                goal={talk.goal}
                isOnGoal={isOnGoal}
                goalDriftSeconds={goalDriftSeconds}
                onTick={incrementElapsed}
                tone={tone}
                showBalance={talk.facilitator.dialogueEquity ?? true}
                showTone={talk.facilitator.sentimentAnalysis ?? true}
                anonymous={talk.facilitator.anonymousMode ?? false}
              />
            </div>
          </section>
          {/* The spoken safety line says there is more here. */}
          <SafetyFold />
        </div>
      </div>

      {/* Nudges from the facilitator, shown to whoever has this page open */}
      {/* Closing one here also takes it off the facilitator's video. */}
      <InterventionOverlay
        talkId={talkId}
        onDismiss={acknowledgeIntervention}
        onTakeBreak={handleTakeBreak}
      />

      {/* Footer Controls */}
      <TalkControls
        onEndTalk={handleEndTalk}
        onPauseFacilitator={handlePauseFacilitator}
        facilitatorPaused={facilitatorPaused}
        isEnding={isEnding}
        isPausing={isPausing}
        resumeRequestedBy={resumeRequestedBy}
        pausedBy={pausedBy}
        partnerName={partnerName}
        meetingUrl={talk.meetingUrl}
      />
    </div>
    </WebSocketDisconnectFallback>
  );
}
