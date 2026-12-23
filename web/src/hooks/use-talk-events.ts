/**
 * WebSocket hook for real-time talk events.
 * Provides connection management with automatic reconnection and event routing.
 */

import { useEffect, useRef, useState, useCallback } from 'react';
import { getWebSocketUrl } from '@/lib/api/client';
import type {
  TalkEvent,
  TalkEventHandlers,
  WebSocketConnectionState,
  BalanceUpdateData,
  TimeRemainingData,
  TalkStateData,
  ParticipantStatusData,
  AIStatusData,
  GoalDriftData,
  ToneUpdateData,
  InterventionClosedData,
  ErrorData,
} from '@/types/events';
import type { Intervention } from '@/types/intervention';

// =============================================================================
// Constants
// =============================================================================

/** Exponential backoff delays for reconnection attempts (in ms) */
const RECONNECT_DELAYS = [1000, 2000, 4000, 8000, 16000];

/** Maximum reconnect attempts before giving up */
const MAX_RECONNECT_ATTEMPTS = 5;

/** Heartbeat interval (30 seconds) to keep connection alive */
const HEARTBEAT_INTERVAL = 30000;

// =============================================================================
// Types
// =============================================================================

export interface UseTalkEventsOptions {
  /** Whether to automatically connect when talkId is provided */
  autoConnect?: boolean;
  /** Event handlers for different event types */
  handlers?: TalkEventHandlers;
  /** Maximum reconnection attempts (default: 5) */
  maxReconnectAttempts?: number;
  /** Set on the invited person's page, which follows with their invite link */
  inviteToken?: string;
}

export interface UseTalkEventsReturn {
  /** Current connection state */
  connectionState: WebSocketConnectionState;
  /** Whether the WebSocket is connected */
  isConnected: boolean;
  /** Current error message, if any */
  error: string | null;
  /** Number of reconnection attempts made */
  reconnectCount: number;
  /** Manually connect to the WebSocket */
  connect: () => void;
  /** Manually disconnect from the WebSocket */
  disconnect: () => void;
  /** Send a message through the WebSocket */
  sendMessage: (message: object) => boolean;
  /** Acknowledge an intervention */
  acknowledgeIntervention: (interventionId: string) => boolean;
  /** Update facilitator settings */
  updateSettings: (settings: Record<string, unknown>) => boolean;
}

// =============================================================================
// Hook Implementation
// =============================================================================

export function useTalkEvents(
  talkId: string | null,
  options: UseTalkEventsOptions = {}
): UseTalkEventsReturn {
  const {
    autoConnect = true,
    handlers = {},
    maxReconnectAttempts = MAX_RECONNECT_ATTEMPTS,
    inviteToken,
  } = options;

  // Refs for WebSocket and timers
  const wsRef = useRef<WebSocket | null>(null);
  const reconnectAttemptRef = useRef(0);
  const reconnectTimeoutRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  /** Set when the server says the talk doesn't exist, so we stop retrying. */
  const fatalRef = useRef(false);
  const heartbeatIntervalRef = useRef<ReturnType<typeof setInterval> | null>(null);

  // Store handlers in ref to avoid re-connections when handlers change
  const handlersRef = useRef(handlers);
  handlersRef.current = handlers;

  // State
  const [connectionState, setConnectionState] = useState<WebSocketConnectionState>('disconnected');
  const [error, setError] = useState<string | null>(null);
  const [reconnectCount, setReconnectCount] = useState(0);

  // -------------------------------------------------------------------------
  // Event Routing
  // -------------------------------------------------------------------------

  const routeEvent = useCallback((event: TalkEvent) => {
    const currentHandlers = handlersRef.current;

    switch (event.type) {
      case 'balance_update':
        currentHandlers.onBalanceUpdate?.(event.data as BalanceUpdateData);
        break;
      case 'time_remaining':
        currentHandlers.onTimeRemaining?.(event.data as TimeRemainingData);
        break;
      case 'session_state':
        currentHandlers.onTalkState?.(event.data as TalkStateData);
        break;
      case 'intervention':
        currentHandlers.onIntervention?.(event.data as Intervention);
        break;
      case 'intervention_closed':
        currentHandlers.onInterventionClosed?.(event.data as InterventionClosedData);
        break;
      case 'escalation':
        currentHandlers.onEscalation?.(event.data as Intervention);
        break;
      case 'participant_status':
        currentHandlers.onParticipantStatus?.(event.data as ParticipantStatusData);
        break;
      case 'ai_status':
        currentHandlers.onAIStatus?.(event.data as AIStatusData);
        break;
      case 'goal_drift':
        currentHandlers.onGoalDrift?.(event.data as GoalDriftData);
        break;
      case 'tone_update':
        currentHandlers.onToneUpdate?.(event.data as ToneUpdateData);
        break;
      case 'error':
        currentHandlers.onError?.(event.data as ErrorData);
        break;
      default:
        console.warn('[useTalkEvents] Unknown event type:', event.type);
    }
  }, []);

  // -------------------------------------------------------------------------
  // Heartbeat Management
  // -------------------------------------------------------------------------

  const startHeartbeat = useCallback(() => {
    // Clear any existing heartbeat
    if (heartbeatIntervalRef.current) {
      clearInterval(heartbeatIntervalRef.current);
    }

    heartbeatIntervalRef.current = setInterval(() => {
      if (wsRef.current?.readyState === WebSocket.OPEN) {
        wsRef.current.send(JSON.stringify({ type: 'ping' }));
      }
    }, HEARTBEAT_INTERVAL);
  }, []);

  const stopHeartbeat = useCallback(() => {
    if (heartbeatIntervalRef.current) {
      clearInterval(heartbeatIntervalRef.current);
      heartbeatIntervalRef.current = null;
    }
  }, []);

  // -------------------------------------------------------------------------
  // Connection Management
  // -------------------------------------------------------------------------

  const clearReconnectTimeout = useCallback(() => {
    if (reconnectTimeoutRef.current) {
      clearTimeout(reconnectTimeoutRef.current);
      reconnectTimeoutRef.current = null;
    }
  }, []);

  // Use ref to store connect function to avoid circular dependency
  const connectRef = useRef<() => void>(() => {});

  const scheduleReconnect = useCallback(() => {
    if (reconnectAttemptRef.current >= maxReconnectAttempts) {
      setConnectionState('error');
      setError(`Failed to connect after ${maxReconnectAttempts} attempts`);
      return;
    }

    const delay = RECONNECT_DELAYS[
      Math.min(reconnectAttemptRef.current, RECONNECT_DELAYS.length - 1)
    ];

    setConnectionState('reconnecting');
    reconnectAttemptRef.current += 1;
    setReconnectCount(reconnectAttemptRef.current);

    reconnectTimeoutRef.current = setTimeout(() => {
      // Trigger reconnect via ref to avoid circular dependency
      connectRef.current();
    }, delay);
  }, [maxReconnectAttempts]);

  const connectInternal = useCallback(() => {
    if (!talkId) {
      console.warn('[useTalkEvents] Cannot connect: no talkId provided');
      return;
    }

    // Clean up existing connection. Detach its handlers first, so closing it
    // doesn't schedule a second reconnect alongside this one.
    if (wsRef.current) {
      const old = wsRef.current;
      old.onopen = null;
      old.onclose = null;
      old.onerror = null;
      old.onmessage = null;
      old.close(1000, 'Replaced');
      wsRef.current = null;
    }
    clearReconnectTimeout();
    fatalRef.current = false;

    setConnectionState('connecting');
    setError(null);

    const query = inviteToken ? `?invite_token=${encodeURIComponent(inviteToken)}` : '';
    const wsUrl = getWebSocketUrl(`/talks/${talkId}/events${query}`);

    try {
      const ws = new WebSocket(wsUrl);
      wsRef.current = ws;

      ws.onopen = () => {
        setConnectionState('connected');
        setError(null);
        reconnectAttemptRef.current = 0;
        setReconnectCount(0);

        // Start heartbeat
        startHeartbeat();

        // Notify handler
        handlersRef.current.onConnect?.();
      };

      ws.onclose = (event) => {
        stopHeartbeat();

        // Don't reconnect on normal closure (1000) or if talkId is null
        if (event.code === 1000 || !talkId) {
          setConnectionState('disconnected');
          handlersRef.current.onDisconnect?.(event.reason || 'Connection closed');
          return;
        }

        // Handle session not found (custom code 4004)
        if (event.code === 4004) {
          fatalRef.current = true;
          setConnectionState('error');
          setError('Call not found');
          handlersRef.current.onDisconnect?.('Call not found');
          return;
        }

        // Attempt reconnection for unexpected closures
        handlersRef.current.onDisconnect?.(event.reason || 'Connection lost');
        scheduleReconnect();
      };

      ws.onerror = (event) => {
        console.error('[useTalkEvents] WebSocket error:', event);
        setError('Connection error');
      };

      ws.onmessage = (event) => {
        try {
          const data = JSON.parse(event.data) as TalkEvent;

          // Handle pong response (ignore, just for keepalive)
          if (data.type === 'pong' as TalkEvent['type']) {
            return;
          }

          routeEvent(data);
        } catch (err) {
          // Leave the message itself out of the log: it can carry what people said.
          console.error('[useTalkEvents] Failed to parse message:', err);
        }
      };
    } catch (err) {
      console.error('[useTalkEvents] Failed to create WebSocket:', err);
      setConnectionState('error');
      setError('Failed to connect');
      scheduleReconnect();
    }
  }, [talkId, inviteToken, startHeartbeat, stopHeartbeat, scheduleReconnect, routeEvent, clearReconnectTimeout]);

  const disconnect = useCallback(() => {
    clearReconnectTimeout();
    stopHeartbeat();

    if (wsRef.current) {
      // Use 1000 (normal closure) to prevent reconnection attempts
      wsRef.current.close(1000, 'Client disconnect');
      wsRef.current = null;
    }

    setConnectionState('disconnected');
    reconnectAttemptRef.current = 0;
    setReconnectCount(0);
  }, [clearReconnectTimeout, stopHeartbeat]);

  const connect = useCallback(() => {
    // Reset reconnect counter on manual connect
    reconnectAttemptRef.current = 0;
    setReconnectCount(0);
    connectInternal();
  }, [connectInternal]);

  // Update ref for reconnection callback
  connectRef.current = connectInternal;

  // -------------------------------------------------------------------------
  // Message Sending
  // -------------------------------------------------------------------------

  const sendMessage = useCallback((message: object): boolean => {
    if (wsRef.current?.readyState !== WebSocket.OPEN) {
      console.warn('[useTalkEvents] Cannot send message: not connected');
      return false;
    }

    try {
      wsRef.current.send(JSON.stringify(message));
      return true;
    } catch (err) {
      console.error('[useTalkEvents] Failed to send message:', err);
      return false;
    }
  }, []);

  const acknowledgeIntervention = useCallback((interventionId: string): boolean => {
    return sendMessage({
      type: 'intervention_ack',
      data: { intervention_id: interventionId },
    });
  }, [sendMessage]);

  const updateSettings = useCallback((settings: Record<string, unknown>): boolean => {
    return sendMessage({
      type: 'update_settings',
      data: settings,
    });
  }, [sendMessage]);

  // -------------------------------------------------------------------------
  // Effect: Auto-connect and cleanup
  // -------------------------------------------------------------------------

  useEffect(() => {
    if (autoConnect && talkId) {
      connect();
    }

    return () => {
      disconnect();
    };
  }, [talkId, autoConnect]); // eslint-disable-line react-hooks/exhaustive-deps
  // Note: connect and disconnect are intentionally omitted to prevent reconnection loops

  // After giving up, try again when the network comes back or the tab is
  // shown again (a phone that slept, a laptop that changed Wi-Fi).
  useEffect(() => {
    if (!talkId || typeof window === 'undefined') return;
    const retry = () => {
      if (document.visibilityState === 'hidden' || fatalRef.current) return;
      const state = wsRef.current?.readyState;
      if (state === WebSocket.OPEN || state === WebSocket.CONNECTING) return;
      if (reconnectTimeoutRef.current) return; // a retry is already scheduled
      reconnectAttemptRef.current = 0;
      setReconnectCount(0);
      connectRef.current();
    };
    window.addEventListener('online', retry);
    document.addEventListener('visibilitychange', retry);
    return () => {
      window.removeEventListener('online', retry);
      document.removeEventListener('visibilitychange', retry);
    };
  }, [talkId]);

  // -------------------------------------------------------------------------
  // Return Value
  // -------------------------------------------------------------------------

  return {
    connectionState,
    isConnected: connectionState === 'connected',
    error,
    reconnectCount,
    connect,
    disconnect,
    sendMessage,
    acknowledgeIntervention,
    updateSettings,
  };
}
