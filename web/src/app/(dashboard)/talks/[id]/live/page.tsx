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
import { Card, CardContent } from '@/components/ui/card';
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
  return invitee?.name || 'Partner';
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
  if (status === 'ended' || status === 'archived') return 'This talk has ended';
  return "This talk hasn't started";
}

function notActiveText(status: string): string {
  switch (status) {
    case 'ended':
    case 'archived':
      return 'You can read the summary from the talk page.';
    case 'pending_consent':
      return "Your partner hasn't accepted the invite yet.";
    case 'ready':
      return 'Start it from the talk page when you are both ready.';
    case 'draft':
      return "The talk setup isn't finished yet.";
    default:
      return "The live screen opens once the talk starts.";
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
        Return to Hub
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
    <div className="flex items-center justify-between p-3 sm:p-4 border-b border-border gap-3">
      <div className="min-w-0 flex-1">
        <h1 className="text-base sm:text-lg font-semibold truncate">Talk with {partnerName}</h1>
        <p className="text-xs sm:text-sm text-muted-foreground">
          {facilitatorPaused ? 'Facilitation Paused' : 'AI Facilitation Active'}
        </p>
      </div>
      <AIStatusIndicator
        status={facilitatorPaused ? 'paused' : (aiStatus as 'idle' | 'listening' | 'preparing' | 'intervening' | 'paused')}
        compact
      />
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
            tone?.label === 'tense' && 'bg-destructive/10 text-destructive'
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
            level >= 0.7 ? 'bg-destructive' : level >= 0.35 ? 'bg-status-warning' : 'bg-status-active'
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
    <div className="space-y-3 sm:space-y-4 p-3 sm:p-4">
      {anonymous && (
        <p className="text-xs text-muted-foreground" data-testid="anonymous-note">
          Anonymous Mode is on. The facilitator calls you Person A and Person B.
        </p>
      )}

      {/* Talk Balance */}
      {showBalance && (
        <Card>
          <CardContent className="p-3 sm:p-4">
            <TalkBalance balance={balance} />
          </CardContent>
        </Card>
      )}

      {/* Room tone */}
      {showTone && (
        <Card>
          <CardContent className="p-3 sm:p-4">
            <RoomTone tone={tone} />
          </CardContent>
        </Card>
      )}

      {/* Timer */}
      <Card>
        <CardContent className="p-3 sm:p-4">
          <TalkTimer
            timeRemaining={timeRemaining}
            elapsedSeconds={elapsedSeconds}
            durationMinutes={durationMinutes}
            onTick={onTick}
            isActive
            className="w-full"
          />
        </CardContent>
      </Card>

      {/* Goal */}
      <GoalSnippet
        goal={goal}
        isOnGoal={isOnGoal}
        driftDurationSeconds={goalDriftSeconds}
      />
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
  partnerName = 'your partner',
}: {
  onEndTalk: () => void;
  onPauseFacilitator: () => void;
  facilitatorPaused: boolean;
  isEnding: boolean;
  isPausing: boolean;
  resumeRequestedBy?: string[];
  pausedBy?: string | null;
  partnerName?: string;
}) {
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
    <div className="p-3 sm:p-4 border-t border-border space-y-2 sm:space-y-3">
      {/* Pause / resume. Once paused, bringing the facilitator back is the next step, so it takes the primary style. */}
      <Button
        variant={facilitatorPaused && !iAsked ? 'default' : 'outline'}
        className="w-full min-h-11 md:h-11"
        onClick={onPauseFacilitator}
        disabled={isPausing || iAsked}
      >
        {isPausing ? (
          <LoadingSpinner className="w-4 h-4" />
        ) : facilitatorPaused ? (
          <PlayIcon className="w-4 h-4" />
        ) : (
          <PauseIcon className="w-4 h-4" />
        )}
        {!facilitatorPaused
          ? 'Pause Facilitation'
          : iAsked
            ? 'Waiting for agreement'
            : theyAsked
              ? 'Agree to Resume'
              : 'Resume Facilitation'}
      </Button>
      {pausedNote && (
        <p className="text-xs text-muted-foreground text-center" role="status">
          {pausedNote}
        </p>
      )}

      {/* End Talk Button */}
      <Button
        variant="destructive"
        className="w-full min-h-11 md:h-11"
        onClick={onEndTalk}
        disabled={isEnding}
      >
        {isEnding ? (
          <LoadingSpinner className="w-4 h-4" />
        ) : (
          <PhoneOffIcon className="w-4 h-4" />
        )}
        End Talk
      </Button>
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
  const { push: pushIntervention } = useInterventionStore();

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

  // ---------------------------------------------------------------------
  // WebSocket Event Handlers
  // ---------------------------------------------------------------------
  const handleBalanceUpdate = useCallback(
    (data: BalanceUpdateData) => {
      setBalance({
        participantA: data.participantA,
        participantB: data.participantB,
        status: data.status,
      });
    },
    [setBalance]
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
        updateParticipants(data.participants);
      }

      // If talk ended, redirect to summary
      if (data.status === 'ended') {
        router.push(`/talks/${talkId}`);
      }
    },
    [updateTalk, updateParticipants, setFacilitatorPaused, setAIStatus, router, talkId]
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
      handleConnect,
      handleDisconnect,
    ]
  );

  // ---------------------------------------------------------------------
  // WebSocket Connection
  // ---------------------------------------------------------------------
  const { connectionState, reconnectCount, connect: reconnectEvents } = useTalkEvents(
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
      console.error('Failed to end talk:', err);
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

  // ---------------------------------------------------------------------
  // Render
  // ---------------------------------------------------------------------

  // Loading state
  if (isLoading) {
    return <LiveTalkSkeleton />;
  }

  // Error state
  if (error) {
    const errorObj = error instanceof Error ? error : new Error('Failed to load talk');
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
    <div className="flex flex-col h-[calc(100vh-4rem)] md:h-screen">
      {/* Connection Status Banner */}
      <ConnectionStatusBanner connectionState={connectionState} reconnectCount={reconnectCount} />

      {/* Header */}
      <TalkHeader
        partnerName={partnerName}
        aiStatus={aiStatus}
        facilitatorPaused={facilitatorPaused}
      />

      {/* Main Content */}
      <div className="flex-1 overflow-y-auto">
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

      {/* Nudges from the facilitator, shown to whoever has this page open */}
      <InterventionOverlay talkId={talkId} />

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
      />
    </div>
    </WebSocketDisconnectFallback>
  );
}
