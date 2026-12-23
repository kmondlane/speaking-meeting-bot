import { useEffect, useState } from "react";
import { getTalk, listGoals } from "@/lib/api";
import { getPartner, listTalkRequests } from "@/lib/api/partners";
import { GOAL_DRAFT_KEY } from "@/components/partners/analysis";

/** What the call starts with, when it was started from somewhere. */
export interface CallStart {
  creatorName?: string;
  /** A person's id, or undefined for a name nobody was picked for. */
  partnerId?: string;
  partnerName?: string;
  relationshipContext?: string;
  goal?: string;
  /** A datetime-local value. */
  scheduledAt?: string;
  durationMinutes?: number;
}

export interface CallStartState {
  ready: boolean;
  start: CallStart;
  /** The accepted request this call answers. */
  from?: { talkId: string; requestId: string };
  /** A goal you kept, and who it is with. */
  savedGoal?: { id: string; partnerId: string };
  /** The time is what they came to set (/talks/new?when=later). */
  later?: boolean;
  error?: string;
}

/** A UTC time as a datetime-local value in the reader's own time zone. */
function toLocalInput(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(
    date.getHours(),
  )}:${pad(date.getMinutes())}`;
}

/** What the server calls a creator who gave no name (app/diadi_access.py UNNAMED), now and before. */
const UNNAMED = ["The other person", "Your partner"];

async function fromRequest(talkId: string, requestId: string): Promise<CallStartState> {
  const [talk, list] = await Promise.all([getTalk(talkId), listTalkRequests(talkId)]);
  const asked = list.requests.find((r) => r.id === requestId);
  if (!asked || asked.status !== "accepted") {
    throw new Error("That request isn't accepted, or already has a call.");
  }
  const creator = talk.participants.find((p) => p.role === "creator");
  return {
    ready: true,
    from: { talkId, requestId },
    start: {
      // The name they already know you by, unless none was given.
      creatorName:
        creator && !UNNAMED.includes(creator.name) ? creator.name : undefined,
      partnerId: talk.partner_id || undefined,
      partnerName: talk.partner_name,
      relationshipContext: talk.relationship_context,
      goal: asked.goal,
      scheduledAt: asked.chosen_time ? toLocalInput(asked.chosen_time) : undefined,
      durationMinutes: talk.duration_minutes,
    },
  };
}

async function fromPartner(partnerId: string, goalId: string | null): Promise<CallStartState> {
  const [partner, list] = await Promise.all([
    getPartner(partnerId).catch(() => {
      throw new Error("Couldn't find that person.");
    }),
    // Without the kept goal the call can still be set up, just without its words.
    goalId ? listGoals().catch(() => null) : null,
  ]);
  // A goal Diadi suggested from your chat, handed over off the URL.
  let goal: string | undefined;
  try {
    const key = GOAL_DRAFT_KEY(partner.id);
    goal = window.sessionStorage.getItem(key) ?? undefined;
    window.sessionStorage.removeItem(key);
  } catch {
    goal = undefined;
  }
  const saved = list?.goals.find(
    (g) => g.stage === "saved" && g.id === goalId && g.partner_id === partner.id,
  );
  return {
    ready: true,
    savedGoal: saved && { id: saved.id, partnerId: partner.id },
    start: {
      partnerId: partner.id,
      partnerName: partner.name,
      relationshipContext: partner.relationship_context,
      goal: saved?.goal ?? goal,
    },
  };
}

/**
 * A call set up from an accepted request (/talks/new?from=<talk>&request=<id>)
 * starts with the person, goal and chosen time filled in. One started from a
 * person's page (/talks/new?partner=<id>) starts with them picked, and with
 * &goal=<id> the goal you kept for them.
 */
export function useCallStart(): CallStartState {
  const [state, setState] = useState<CallStartState>({ ready: false, start: {} });
  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const talkId = params.get("from");
    const requestId = params.get("request");
    const partnerId = params.get("partner");
    const later = params.get("when") === "later";
    let cancelled = false;
    const loading: Promise<CallStartState> =
      talkId && requestId
        ? fromRequest(talkId, requestId)
        : partnerId
          ? fromPartner(partnerId, params.get("goal"))
          : Promise.resolve({ ready: true, start: {} });
    loading
      .catch(
        (err: unknown): CallStartState => ({
          ready: true,
          start: {},
          error: err instanceof Error ? err.message : "Couldn't load that request.",
        }),
      )
      .then((next) => {
        if (!cancelled) setState({ ...next, later });
      });
    return () => {
      cancelled = true;
    };
  }, []);
  return state;
}
