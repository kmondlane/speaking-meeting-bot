/**
 * Talk Balance Component
 *
 * Displays a horizontal bicolor bar showing the real-time talk balance
 * between two participants. Updates every 1-2 seconds via WebSocket.
 *
 * Visual design:
 * - Horizontal bar split proportionally between participants
 * - Participant names at each end, and the balance in words (never percentages)
 * - Color coding based on balance status (balanced, mild, severe imbalance)
 */

'use client';

import { cn } from '@/lib/utils';
import type { TalkBalanceMetrics, BalanceStatus } from '@/types/talk';

// =============================================================================
// Types
// =============================================================================

interface TalkBalanceProps {
  /** Balance metrics from WebSocket events */
  balance: TalkBalanceMetrics | null;
  /** Optional compact mode for smaller displays */
  compact?: boolean;
  /** Optional className for container styling */
  className?: string;
  /** Show participant names */
  showNames?: boolean;
}

// =============================================================================
// Helper Functions
// =============================================================================

/**
 * Get colors for the balance bar based on status
 */
function getBalanceColors(status: BalanceStatus): {
  left: string;
  right: string;
  statusBg: string;
  statusText: string;
} {
  switch (status) {
    case 'balanced':
      return {
        left: 'bg-secondary',
        right: 'bg-primary',
        statusBg: 'bg-status-active/10',
        statusText: 'text-status-active',
      };
    case 'mild_imbalance':
      return {
        left: 'bg-status-warning',
        right: 'bg-primary',
        statusBg: 'bg-status-warning/10',
        statusText: 'text-status-warning',
      };
    case 'severe_imbalance':
      return {
        left: 'bg-status-error',
        right: 'bg-primary',
        statusBg: 'bg-status-error/10',
        statusText: 'text-status-error',
      };
  }
}

/**
 * Get human-readable status label
 */
function getStatusLabel(status: BalanceStatus): string {
  switch (status) {
    case 'balanced':
      return 'Even';
    case 'mild_imbalance':
    case 'severe_imbalance':
      return 'Uneven';
  }
}

// =============================================================================
// Components
// =============================================================================

/**
 * Balance bar skeleton shown while loading
 */
function TalkBalanceSkeleton({ compact }: { compact?: boolean }) {
  return (
    <div className={cn('w-full', compact ? 'space-y-1' : 'space-y-2')}>
      <div className="flex items-center justify-between">
        <div className="h-3 w-16 animate-pulse rounded bg-muted" />
        <div className="h-3 w-24 animate-pulse rounded bg-muted" />
        <div className="h-3 w-16 animate-pulse rounded bg-muted" />
      </div>
      <div
        className={cn(
          'w-full animate-pulse rounded-full bg-muted',
          compact ? 'h-2' : 'h-3'
        )}
      />
    </div>
  );
}

/** Seconds as m:ss. */
function formatSpeakingTime(totalSeconds: number): string {
  const safe = Math.max(0, Math.floor(totalSeconds));
  const minutes = Math.floor(safe / 60);
  const seconds = safe % 60;
  return `${minutes}:${seconds.toString().padStart(2, '0')}`;
}

/**
 * Main Talk Balance component
 */
export function TalkBalance({
  balance,
  compact = false,
  className,
  showNames = true,
}: TalkBalanceProps) {
  // Show skeleton while loading
  if (!balance) {
    return <TalkBalanceSkeleton compact={compact} />;
  }

  const { participantA, participantB, status } = balance;
  const colors = getBalanceColors(status);
  const statusLabel = getStatusLabel(status);

  // Ensure percentages are valid (0-100)
  const leftPercent = Math.max(0, Math.min(100, participantA.percentage));
  const rightPercent = Math.max(0, Math.min(100, participantB.percentage));

  return (
    <div className={cn('w-full', compact ? 'space-y-1' : 'space-y-2', className)}>
      {/* Header row: Names and status */}
      <div className="flex items-center justify-between text-xs">
        {/* Left participant */}
        <div className="flex items-center gap-1.5">
          {showNames && (
            <span className="font-medium text-foreground truncate max-w-[80px]">
              {participantA.name}
            </span>
          )}
        </div>

        {/* Center: Status badge */}
        <div
          className={cn(
            'px-2 py-0.5 rounded-full text-[10px] font-medium uppercase tracking-wider',
            colors.statusBg,
            colors.statusText
          )}
        >
          {statusLabel}
        </div>

        {/* Right participant */}
        <div className="flex items-center gap-1.5">
          {showNames && (
            <span className="font-medium text-foreground truncate max-w-[80px]">
              {participantB.name}
            </span>
          )}
        </div>
      </div>

      {/* Balance bar */}
      <div
        className={cn(
          'relative w-full overflow-hidden rounded-full bg-muted',
          compact ? 'h-2' : 'h-3'
        )}
        role="progressbar"
        aria-label="Talk balance"
        aria-valuenow={leftPercent}
        aria-valuetext={statusLabel}
        aria-valuemin={0}
        aria-valuemax={100}
      >
        {/* Left segment (Participant A) */}
        <div
          className={cn(
            'absolute left-0 top-0 h-full transition-all duration-500 ease-out',
            colors.left
          )}
          style={{ width: `${leftPercent}%` }}
        />
        {/* Right segment (Participant B) - starts where left ends */}
        <div
          className={cn(
            'absolute right-0 top-0 h-full transition-all duration-500 ease-out',
            colors.right
          )}
          style={{ width: `${rightPercent}%` }}
        />
      </div>

      {/* Speaking timer, when the server sends speaking time */}
      {!compact &&
        typeof participantA.seconds === 'number' &&
        typeof participantB.seconds === 'number' && (
          <div
            className="flex items-center justify-between text-xs text-muted-foreground tabular-nums"
            data-testid="speaking-timer"
          >
            <span>{formatSpeakingTime(participantA.seconds)} speaking</span>
            <span>{formatSpeakingTime(participantB.seconds)} speaking</span>
          </div>
        )}

      {/* Optional: Section header for context */}
      {!compact && (
        <p className="text-[10px] text-center text-muted-foreground uppercase tracking-widest">
          Talk Balance
        </p>
      )}
    </div>
  );
}

export default TalkBalance;
