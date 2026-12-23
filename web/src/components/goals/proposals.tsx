"use client";

import * as React from "react";
import Link from "next/link";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowRight, ChevronDown, Flag, Lock, PenLine } from "lucide-react";
import { cn } from "@/lib/utils";
import {
  acceptGoalProposal,
  dismissGoalProposal,
  listGoals,
  parseError,
  removeSavedGoal,
} from "@/lib/api";
import type { GoalItem, GoalProposal, PartnerDetail } from "@/lib/api/types";
import { PersonPicture } from "@/components/partners";
import { AddGoal } from "@/components/goals/add-goal";
import { GrowthSteps } from "@/components/partners/dashboard";
import { usePartnerAnalysis } from "@/components/partners/analysis";
import { WRITE_ABOUT_KEY, firstNameOf, writePath } from "@/components/write/suggestions";

/**
 * Goals Diadi proposes for people you have no open goal with, after the
 * suggestion cards of the Stitch Goals screen (diadi_home_hub_6: a tag, the
 * goal, why, and two round buttons). Each comes from a talk you had or
 * messages you brought in, and says which; with neither, nothing shows. The
 * design's "+12% emotional safety" tag names the source instead. A goal is
 * private to one person until they bring it into a call; most goals move along
 * by message, so writing is what a kept goal offers first.
 */

const GOAL_MAX = 200;

const FOCUS = "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2";
const PRIMARY = cn(
  "inline-flex min-h-12 items-center justify-center gap-2 rounded-full bg-primary px-6 text-sm font-bold text-primary-foreground transition-colors hover:bg-secondary disabled:opacity-60",
  FOCUS,
);
const SOFT = cn(
  "inline-flex min-h-12 items-center justify-center rounded-full bg-muted px-6 text-sm font-bold transition-colors hover:bg-muted/70 disabled:opacity-60",
  FOCUS,
);
const QUIET = cn(
  "inline-flex min-h-12 items-center px-3 text-sm font-semibold text-muted-foreground hover:text-foreground disabled:opacity-60",
  FOCUS,
);

function day(iso: string): string {
  return new Date(iso).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
}

function useRefreshGoals() {
  const queryClient = useQueryClient();
  return (partnerId: string) =>
    Promise.all([
      queryClient.invalidateQueries({ queryKey: ["goals"] }),
      // A dismissed goal goes from the read of the chat too.
      queryClient.invalidateQueries({ queryKey: ["analysis", partnerId] }),
    ]);
}

/** Where a proposal comes from: the talk to open, or the messages to unfold. */
function Source({ proposal }: { proposal: GoalProposal }) {
  const [open, setOpen] = React.useState(false);
  const id = React.useId();
  const look = cn(
    "inline-flex min-h-11 items-center gap-1 text-xs font-bold uppercase tracking-widest text-secondary hover:underline",
    FOCUS,
  );
  if (proposal.source === "talk") {
    if (!proposal.talk_path || !proposal.talk_at) return null;
    return (
      <Link href={proposal.talk_path} className={look}>
        From your call on {day(proposal.talk_at)}
        <ArrowRight className="h-4 w-4" aria-hidden="true" />
      </Link>
    );
  }
  const count = proposal.quotes.length;
  return (
    <div>
      <button type="button" aria-expanded={open} aria-controls={id} onClick={() => setOpen((v) => !v)} className={look}>
        From {count} {count === 1 ? "message" : "messages"}
        <ChevronDown className={cn("h-4 w-4 transition-transform", open && "rotate-180")} aria-hidden="true" />
      </button>
      {open && (
        <ul id={id} aria-label="Where this comes from" className="mt-1 space-y-2">
          {proposal.quotes.map((q, i) => (
            <li key={i} className="rounded-2xl bg-muted/60 px-4 py-3 text-sm">
              <span className="block text-xs font-semibold text-muted-foreground">
                {q.from_me ? "You" : proposal.partner_name} · {day(q.sent_at)}
              </span>
              <span className="block [overflow-wrap:anywhere]">&ldquo;{q.text}&rdquo;</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

/** One proposed goal, to accept, edit first, or dismiss. */
export function GoalProposalCard({ proposal }: { proposal: GoalProposal }) {
  const refresh = useRefreshGoals();
  // The proposal being edited, held: a new read of the chat can replace the
  // one offered, and what you're writing must not go with it.
  const [editing, setEditing] = React.useState<GoalProposal | null>(null);
  const [text, setText] = React.useState("");
  const fieldId = React.useId();
  const accept = useMutation({
    mutationFn: (goal: string) => acceptGoalProposal(editing ?? proposal, goal),
    onSuccess: async () => {
      await refresh(proposal.partner_id);
      setEditing(null);
    },
  });
  const dismiss = useMutation({
    mutationFn: () => dismissGoalProposal(proposal),
    onSuccess: () => refresh(proposal.partner_id),
  });
  const busy = accept.isPending || dismiss.isPending;
  const error = accept.error ?? dismiss.error;
  const startEditing = () => {
    setText(proposal.goal);
    setEditing(proposal);
  };
  return (
    <article
      aria-label={`Suggested goal with ${proposal.partner_name}`}
      data-testid="goal-proposal"
      className="rounded-[2rem] border border-primary/15 bg-card p-6 shadow-sm"
    >
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2 text-xs text-muted-foreground">
        <span className="inline-flex items-center gap-1.5 rounded-full bg-primary/10 px-3 py-1 font-bold uppercase tracking-wider text-secondary">
          <Flag className="h-3.5 w-3.5" aria-hidden="true" />
          Suggested goal
        </span>
        <span className="flex items-center gap-2 text-sm">
          <PersonPicture partnerId={proposal.partner_id} name={proposal.partner_name} className="h-9 w-9 text-base" />
          With {proposal.partner_name}
        </span>
      </div>
      {editing ? (
        <form
          className="mt-4 space-y-4"
          onSubmit={(e) => {
            e.preventDefault();
            if (text.trim() && !busy) accept.mutate(text.trim());
          }}
        >
          <div>
            <label htmlFor={fieldId} className="text-sm font-semibold">
              Your goal, in your words
            </label>
            <textarea
              id={fieldId}
              autoFocus
              rows={3}
              maxLength={GOAL_MAX}
              value={text}
              onChange={(e) => setText(e.target.value)}
              className={cn("mt-2 w-full rounded-2xl border border-border bg-background p-4 font-serif text-lg", FOCUS)}
            />
          </div>
          <div className="flex flex-wrap gap-2">
            <button type="submit" disabled={busy || !text.trim()} className={PRIMARY}>
              Save goal
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={() => setEditing(null)}
              className={QUIET}
            >
              Cancel
            </button>
          </div>
        </form>
      ) : (
        <>
          <h3 className="mt-4 font-serif text-2xl font-semibold leading-snug [overflow-wrap:anywhere]">
            {proposal.goal}
          </h3>
          <p className="mt-2 text-sm leading-relaxed text-muted-foreground">{proposal.why}</p>
          <Source proposal={proposal} />
          <div className="mt-3 flex flex-wrap items-center gap-2">
            <button type="button" disabled={busy} onClick={() => accept.mutate(proposal.goal)} className={PRIMARY}>
              Accept
            </button>
            <button type="button" disabled={busy} onClick={startEditing} className={SOFT}>
              Edit
            </button>
            <button type="button" disabled={busy} onClick={() => dismiss.mutate()} className={QUIET}>
              Dismiss
            </button>
          </div>
        </>
      )}
      {error && (
        <p role="alert" className="mt-3 text-sm text-destructive">
          {parseError(error).message}
        </p>
      )}
      <p className="mt-4 flex items-start gap-1.5 text-xs text-muted-foreground">
        <Lock className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
        Only you see this, unless you bring it into a call with {proposal.partner_name}.
      </p>
    </article>
  );
}

const PROPOSALS_SHOWN = 3;

/** The Goals hub's suggestions, one a person. Nothing when there are none. */
export function GoalProposals({ proposals }: { proposals: GoalProposal[] }) {
  const [all, setAll] = React.useState(false);
  if (proposals.length === 0) return null;
  const shown = all ? proposals : proposals.slice(0, PROPOSALS_SHOWN);
  return (
    <section aria-labelledby="proposals-heading" className="space-y-4">
      <div>
        <h2 id="proposals-heading" className="font-serif text-2xl font-bold">
          Suggested goals
        </h2>
        <p className="mt-1 text-sm text-muted-foreground">
          For people you have no open goal with, from your own chats and calls. Only you see them.
        </p>
      </div>
      {shown.map((p) => (
        <GoalProposalCard key={p.partner_id} proposal={p} />
      ))}
      {proposals.length > shown.length && (
        <button type="button" onClick={() => setAll(true)} className={SOFT}>
          Show {proposals.length - shown.length} more
        </button>
      )}
    </section>
  );
}

/** A goal you kept: write to them about it, bring it into a call, or stop
 * keeping it. */
export function SavedGoalActions({ goal, className }: { goal: GoalItem; className?: string }) {
  const refresh = useRefreshGoals();
  const remove = useMutation({
    mutationFn: () => removeSavedGoal(goal.id),
    onSuccess: () => refresh(goal.partner_id),
  });
  // What to write about goes along in this tab's storage, never in the address.
  const carry = () => {
    try {
      window.sessionStorage.setItem(WRITE_ABOUT_KEY(goal.partner_id), goal.goal);
    } catch {
      // Private browsing without storage: it just starts empty.
    }
  };
  return (
    <div className={className}>
      <div className="flex flex-wrap items-center gap-2">
        <Link href={writePath(goal.partner_id)} onClick={carry} className={PRIMARY}>
          <PenLine className="h-4 w-4" aria-hidden="true" />
          Write to {firstNameOf(goal.partner_name)}
        </Link>
        <Link href={goal.open_path} className={QUIET}>
          Plan a call
        </Link>
        <button type="button" disabled={remove.isPending} onClick={() => remove.mutate()} className={QUIET}>
          Remove
        </button>
      </div>
      {remove.error && (
        <p role="alert" className="mt-2 text-sm text-destructive">
          {parseError(remove.error).message}
        </p>
      )}
    </div>
  );
}

/** Goals in a call being planned or under way: no longer only yours. */
const IN_A_CALL: ReadonlySet<GoalItem["stage"]> = new Set<GoalItem["stage"]>(["asked", "setting_up", "live"]);

/**
 * On someone's page, always: the goals you kept with them, the ones in a call
 * you're planning together, one Diadi proposes when you have none open, the
 * growth path folded under them, and "Add goal" to keep one of your own. It never disappears for want of a goal:
 * with none, it says so and offers to add one.
 *
 * Fetched again with everyone's statuses (hooks/use-people-changes.ts), so a
 * goal kept or put away elsewhere shows here without a reload.
 */
export function PartnerGoals({ partner }: { partner: PartnerDetail }) {
  const { data, isLoading, error, refetch } = useQuery({ queryKey: ["goals"], queryFn: listGoals });
  const [adding, setAdding] = React.useState(false);
  // A read of the chat that finishes while the page is open can bring one.
  const analysis = usePartnerAnalysis(partner).data;
  const reading = analysis?.status === "reading" || !!analysis?.updating;
  const wasReading = React.useRef(false);
  React.useEffect(() => {
    if (wasReading.current && !reading) void refetch();
    wasReading.current = reading;
  }, [reading, refetch]);

  const mine = data?.goals.filter((g) => g.partner_id === partner.id) ?? [];
  const saved = mine.filter((g) => g.stage === "saved");
  const planned = mine.filter((g) => IN_A_CALL.has(g.stage));
  const proposal = data?.proposals.find((p) => p.partner_id === partner.id);
  const none = !!data && saved.length === 0 && planned.length === 0 && !proposal;
  const headingId = React.useId();

  return (
    <section aria-labelledby={headingId} className="space-y-4" data-testid="partner-goals">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 id={headingId} className="flex items-center gap-2 font-serif text-xl font-semibold">
          <Flag className="h-5 w-5 text-secondary" aria-hidden="true" />
          Goals with {partner.name}
        </h2>
        {!adding && (
          <button type="button" onClick={() => setAdding(true)} className={SOFT}>
            Add goal
          </button>
        )}
      </div>

      {adding && (
        <AddGoal partner={{ id: partner.id, name: partner.name }} onDone={() => setAdding(false)} />
      )}

      {isLoading && <div className="h-24 rounded-[2rem] bg-muted animate-pulse" aria-busy="true" />}
      {error && (
        <p role="alert" className="text-sm text-destructive">
          {parseError(error).message}{" "}
          <button type="button" onClick={() => void refetch()} className="font-semibold underline">
            Try again
          </button>
        </p>
      )}

      {saved.map((goal) => (
        <section
          key={goal.id}
          aria-label={`Your goal with ${partner.name}`}
          className="rounded-[2rem] bg-card p-6 shadow-sm"
          data-testid="partner-goal"
        >
          <p className="flex items-center gap-2 text-xs font-bold uppercase tracking-widest text-secondary">
            <PersonPicture partnerId={partner.id} name={partner.name} className="h-9 w-9 text-base normal-case tracking-normal" />
            Your goal with {partner.name}
          </p>
          <p className="mt-1 text-xs text-muted-foreground">Only you see it, unless you bring it into a call.</p>
          <h3 className="mt-3 font-serif text-xl font-semibold leading-snug [overflow-wrap:anywhere]">{goal.goal}</h3>
          <SavedGoalActions goal={goal} className="mt-4" />
        </section>
      ))}

      {planned.length > 0 && (
        <ul className="space-y-2" aria-label={`Goals in a call with ${partner.name}`}>
          {planned.map((goal) => (
            <li key={goal.id}>
              <Link
                href={goal.open_path}
                className={cn(
                  "flex items-center justify-between gap-3 rounded-2xl bg-card p-4 shadow-sm hover:bg-muted/50",
                  FOCUS,
                )}
              >
                <span className="min-w-0">
                  <span className="block text-xs font-bold uppercase tracking-widest text-muted-foreground">
                    {goal.stage === "live" ? "In a call now" : goal.stage === "asked" ? "A call asked for" : "In a call you're planning"}
                  </span>
                  <span className="mt-1 block font-semibold [overflow-wrap:anywhere]">{goal.goal}</span>
                </span>
                <ArrowRight className="h-4 w-4 shrink-0" aria-hidden="true" />
              </Link>
            </li>
          ))}
        </ul>
      )}

      {proposal && <GoalProposalCard proposal={proposal} />}

      {/* The growth path belongs to the goals. It waits for them, so that a
          goal shown above is never repeated as a step. */}
      {data && (
        <GrowthSteps
          partner={partner}
          shown={[...saved, ...planned, ...(proposal ? [proposal] : [])].map((g) => g.goal)}
        />
      )}

      {none && !adding && (
        <p className="flex items-start gap-1.5 text-sm text-muted-foreground" data-testid="partner-goals-none">
          <Lock className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
          No goal with {firstNameOf(partner.name)} yet. Only you see a goal you add, unless you bring
          it into a call.
        </p>
      )}
    </section>
  );
}
