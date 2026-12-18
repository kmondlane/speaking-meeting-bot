'use client';

import * as React from 'react';
import { Share2, Download, ArrowLeft } from 'lucide-react';
import { cn } from '@/lib/utils';
import { Button } from '@/components/ui/button';
import {
  Card,
  CardContent,
  CardHeader,
  CardTitle,
} from '@/components/ui/card';
import type { TalkSummary, TalkBalanceMetrics } from '@/types/talk';

// =============================================================================
// Types
// =============================================================================

interface SynthesisBoardProps {
  summary: TalkSummary;
  sessionTitle?: string;
  endedAt?: string;
  onBack?: () => void;
  onShare?: () => void;
  onDownload?: () => void;
  className?: string;
}

interface SynthesisBoardHeaderProps {
  sessionTitle?: string;
  endedAt?: string;
  onBack?: () => void;
  onShare?: () => void;
  onDownload?: () => void;
}

interface ConsensusSummaryCardProps {
  summary: string;
  className?: string;
}

interface TalkMetricsProps {
  durationMinutes: number;
  interventionCount: number;
  balance: TalkBalanceMetrics;
  className?: string;
}

// =============================================================================
// Helper Functions
// =============================================================================

function formatDate(dateString?: string): string {
  if (!dateString) return '';
  const date = new Date(dateString);
  return date.toLocaleDateString('en-US', {
    weekday: 'short',
    month: 'short',
    day: 'numeric',
    hour: 'numeric',
    minute: '2-digit',
  });
}

function formatDuration(minutes: number): string {
  if (minutes < 60) {
    return `${minutes}m`;
  }
  const hours = Math.floor(minutes / 60);
  const remainingMinutes = minutes % 60;
  return remainingMinutes > 0 ? `${hours}h ${remainingMinutes}m` : `${hours}h`;
}

function getBalanceColor(status: TalkBalanceMetrics['status']): string {
  switch (status) {
    case 'balanced':
      return 'text-status-active';
    case 'mild_imbalance':
      return 'text-status-warning';
    case 'severe_imbalance':
      return 'text-destructive';
    default:
      return 'text-muted-foreground';
  }
}

// =============================================================================
// Sub-Components
// =============================================================================

/**
 * Header for the synthesis board with navigation and actions.
 */
function SynthesisBoardHeader({
  sessionTitle,
  endedAt,
  onBack,
  onShare,
  onDownload,
}: SynthesisBoardHeaderProps) {
  return (
    <div className="flex flex-col gap-4 sm:flex-row sm:flex-wrap sm:items-center sm:justify-between">
      {/* Left side: Navigation and badge */}
      <div className="flex items-center gap-3 sm:gap-4">
        {onBack && (
          <Button
            variant="ghost"
            size="sm"
            onClick={onBack}
            className="h-11 w-11 p-0 sm:h-8 sm:w-auto sm:px-2 shrink-0"
          >
            <ArrowLeft className="h-4 w-4" />
            <span className="sr-only">Back</span>
          </Button>
        )}
        <div className="flex flex-col gap-1 min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="section-header text-secondary text-xs">
              RECAP 1 / SYNTHESIS BOARD
            </h1>
            <span className="inline-flex items-center rounded-full bg-secondary/10 px-2 py-0.5 text-xs font-medium text-secondary whitespace-nowrap">
              RECAP MODE
            </span>
          </div>
          {(sessionTitle || endedAt) && (
            <p className="text-sm text-muted-foreground truncate">
              {sessionTitle && <span>{sessionTitle}</span>}
              {sessionTitle && endedAt && <span className="mx-1 sm:mx-2">-</span>}
              {endedAt && <span className="whitespace-nowrap">{formatDate(endedAt)}</span>}
            </p>
          )}
        </div>
      </div>

      {/* Right side: Actions */}
      <div className="flex flex-wrap items-center gap-2 w-full sm:w-auto">
        {onShare && (
          <Button variant="outline" size="sm" onClick={onShare} className="flex-1 sm:flex-none text-xs sm:text-sm">
            <Share2 className="mr-1 sm:mr-2 h-4 w-4" />
            <span>Share</span>
          </Button>
        )}
        {onDownload && (
          <Button variant="secondary" size="sm" onClick={onDownload} className="flex-1 sm:flex-none text-xs sm:text-sm">
            <Download className="mr-1 sm:mr-2 h-4 w-4" />
            <span>Save as PDF</span>
          </Button>
        )}
      </div>
    </div>
  );
}

/**
 * Card displaying the AI-generated consensus summary.
 */
function ConsensusSummaryCard({ summary, className }: ConsensusSummaryCardProps) {
  return (
    <Card className={cn('border-secondary/20', className)}>
      <CardHeader className="pb-3">
        <CardTitle className="flex items-center gap-2 text-base">
          <span className="section-header text-secondary">
            AI CONSENSUS SUMMARY
          </span>
        </CardTitle>
      </CardHeader>
      <CardContent>
        <blockquote className="border-l-4 border-secondary pl-4">
          <p className="font-serif text-lg italic leading-relaxed text-foreground/90">
            &ldquo;{summary}&rdquo;
          </p>
        </blockquote>
      </CardContent>
    </Card>
  );
}

/**
 * Session metrics display showing duration, interventions, and balance.
 */
function TalkMetrics({
  durationMinutes,
  interventionCount,
  balance,
  className,
}: TalkMetricsProps) {
  return (
    <div
      className={cn(
        // One row, with the middle column as wide as its long label; stacked
        // on phones too narrow for that.
        'grid gap-y-4 min-[375px]:grid-cols-[minmax(0,1fr)_auto_minmax(0,1fr)] sm:grid-cols-3',
        className
      )}
    >
      {/* Duration */}
      <div className="px-1 text-center">
        <p className="section-header mb-1 text-[0.6875rem] tracking-[0.06em] sm:text-section-header sm:tracking-widest">DURATION</p>
        <p className="text-xl sm:text-2xl font-semibold tabular-nums">{formatDuration(durationMinutes)}</p>
      </div>

      {/* Interventions */}
      <div className="border-border px-2 text-center min-[375px]:border-x">
        <p className="section-header mb-1 text-[0.6875rem] tracking-[0.06em] sm:text-section-header sm:tracking-widest">INTERVENTIONS</p>
        <p className="text-xl sm:text-2xl font-semibold tabular-nums">{interventionCount}</p>
      </div>

      {/* Balance */}
      <div className="px-1 text-center">
        <p className="section-header mb-1 text-[0.6875rem] tracking-[0.06em] sm:text-section-header sm:tracking-widest">BALANCE</p>
        <div className="flex flex-col items-center">
          <p className="whitespace-nowrap text-[0.9375rem] font-semibold tabular-nums sm:text-lg">
            {balance.participantA.percentage}% / {balance.participantB.percentage}%
          </p>
          <span
            className={cn(
              'text-xs font-medium uppercase',
              getBalanceColor(balance.status)
            )}
          >
            {balance.status.replace('_', ' ')}
          </span>
        </div>
      </div>
    </div>
  );
}

// =============================================================================
// Main Component
// =============================================================================

/**
 * SynthesisBoard - Main post-session summary view.
 *
 * Displays the AI consensus summary, key metrics, and provides
 * actions for sharing and downloading the recap.
 *
 * Reference: requirements.md Section 6.9 Post-Session Recap Design
 */
export function SynthesisBoard({
  summary,
  sessionTitle,
  endedAt,
  onBack,
  onShare,
  onDownload,
  className,
}: SynthesisBoardProps) {
  return (
    <div className={cn('space-y-6', className)}>
      {/* Header with navigation and actions */}
      <SynthesisBoardHeader
        sessionTitle={sessionTitle}
        endedAt={endedAt}
        onBack={onBack}
        onShare={onShare}
        onDownload={onDownload}
      />

      {/* Main consensus summary card */}
      <ConsensusSummaryCard summary={summary.consensusSummary} />

      {/* Session metrics */}
      <Card>
        <CardContent className="pt-6">
          <TalkMetrics
            durationMinutes={summary.durationMinutes}
            interventionCount={summary.interventionCount}
            balance={summary.balance}
          />
        </CardContent>
      </Card>
    </div>
  );
}

/**
 * SynthesisBoardSkeleton - Loading skeleton for the synthesis board.
 */
export function SynthesisBoardSkeleton() {
  return (
    <div className="space-y-6">
      {/* Header skeleton */}
      <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
        <div className="space-y-2 flex-1 min-w-0">
          <div className="h-4 w-48 max-w-full animate-pulse rounded bg-muted" />
          <div className="h-3 w-32 animate-pulse rounded bg-muted" />
        </div>
        <div className="flex gap-2 w-full sm:w-auto">
          <div className="h-9 flex-1 sm:flex-none sm:w-24 animate-pulse rounded-button bg-muted" />
          <div className="h-9 flex-1 sm:flex-none sm:w-28 animate-pulse rounded-button bg-muted" />
        </div>
      </div>

      {/* Summary card skeleton */}
      <Card>
        <CardHeader className="pb-3">
          <div className="h-4 w-40 animate-pulse rounded bg-muted" />
        </CardHeader>
        <CardContent>
          <div className="space-y-2 border-l-4 border-muted pl-4">
            <div className="h-5 w-full animate-pulse rounded bg-muted" />
            <div className="h-5 w-4/5 animate-pulse rounded bg-muted" />
            <div className="h-5 w-3/4 animate-pulse rounded bg-muted" />
          </div>
        </CardContent>
      </Card>

      {/* Metrics skeleton */}
      <Card>
        <CardContent className="pt-6">
          <div className="grid grid-cols-3 gap-4">
            {[1, 2, 3].map((i) => (
              <div key={i} className="flex flex-col items-center gap-2">
                <div className="h-3 w-20 animate-pulse rounded bg-muted" />
                <div className="h-7 sm:h-8 w-16 animate-pulse rounded bg-muted" />
              </div>
            ))}
          </div>
        </CardContent>
      </Card>
    </div>
  );
}

export { SynthesisBoardHeader, ConsensusSummaryCard, TalkMetrics };
