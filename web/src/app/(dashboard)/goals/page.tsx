"use client";

import * as React from "react";
import Link from "next/link";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CalendarDays, Check, ArrowRight, PenLine, Plus, Search } from "lucide-react";
import { cn } from "@/lib/utils";
import { AccountAvatar } from "@/components/account";
import { InlineErrorFallback } from "@/components/error";
import { PersonPicture } from "@/components/partners";
import { AddGoal } from "@/components/goals/add-goal";
import { GoalProposals, SavedGoalActions } from "@/components/goals/proposals";
import { UnheardLabel } from "@/components/recap/summary-note";
import { listGoals, parseError, postFollowUp } from "@/lib/api";
import type { GoalItem, GoalList, GoalStage, GoalStep } from "@/lib/api/types";

/**
 * The Goals hub, after the Stitch Goals screens (diadi_home_hub_3, _4, _6,
 * _7). A goal is what a talk set out to do; its steps are the agreements
 * and actions from the talk's summary, which both people tick off. Left out
 * of the design: categories (Mediation, Prep, Reflection; Repair, Maintain,
 * Build), the "+12% emotional safety" tags and the "Strategic focus" card,
 * because nothing real stands behind them. Progress is a count: "1 of 3 done".
 * For people with no open goal, Diadi proposes one from a real talk or chat
 * (components/goals/proposals.tsx), and nothing when there is none. "Add
 * goal" keeps one of your own; it doesn't plan a call.
 */

type Filter = "all" | "coming" | "follow_up" | "done";

const FILTERS: { key: Filter; label: string; stages: GoalStage[] }[] = [
  { key: "all", label: "All", stages: ["setting_up", "live", "asked", "saved", "follow_up", "done"] },
  { key: "coming", label: "Planned", stages: ["setting_up", "live", "asked", "saved"] },
  { key: "follow_up", label: "Follow-ups", stages: ["follow_up"] },
  { key: "done", label: "Done", stages: ["done"] },
];

function day(iso: string): string {
  return new Date(iso).toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short" });
}

function where(goal: GoalItem): string {
  const name = goal.partner_name;
  // Untouched steps from a summary that never heard the call aren't counted.
  const steps = goal.steps.filter((step) => !step.unheard).length;
  switch (goal.stage) {
    case "setting_up":
      if (goal.talk_status === "draft") return "Not sent yet";
      if (goal.talk_status === "pending_consent") return `Waiting for ${name} to accept`;
      return goal.scheduled_at ? `Call on ${day(goal.scheduled_at)}` : "Ready to start";
    case "live":
      return goal.talk_status === "paused" ? "Paused" : "Happening now";
    case "asked":
      return goal.asked_by_you ? `You asked ${name} for a call` : `${name} asked you for a call`;
    case "saved":
      return "Only you see this";
    case "follow_up":
      return `${goal.steps_done} of ${steps} done`;
    default:
      return steps > 0 ? `All ${steps} done` : "Call ended";
  }
}

export default function GoalsPage() {
  const { data, isLoading, error, refetch } = useQuery({ queryKey: ["goals"], queryFn: listGoals });
  const [filter, setFilter] = React.useState<Filter>("all");
  const [query, setQuery] = React.useState("");
  const [adding, setAdding] = React.useState(false);
  const addButton = React.useRef<HTMLButtonElement>(null);

  const goals = data?.goals ?? [];
  const proposals = data?.proposals ?? [];
  const stages = FILTERS.find((f) => f.key === filter)?.stages ?? [];
  const words = query.trim().toLowerCase();
  const shown = goals.filter(
    (g) =>
      stages.includes(g.stage) &&
      (!words || g.goal.toLowerCase().includes(words) || g.partner_name.toLowerCase().includes(words)),
  );
  // One for each person; putting it away shows their next one.
  const proposed =
    filter === "all" || filter === "coming"
      ? proposals.filter(
          (p, i) =>
            proposals.findIndex((other) => other.partner_id === p.partner_id) === i &&
            (!words || p.goal.toLowerCase().includes(words) || p.partner_name.toLowerCase().includes(words)),
        )
      : [];
  // The design's dark "active path" card: the next talk that's live or being set up.
  const next = shown.filter((g) => g.stage === "live" || g.stage === "setting_up").at(-1);
  const rest = shown.filter((g) => g !== next);

  return (
    <div className="page page-wide flex flex-col gap-6">
      <header className="flex items-center gap-3">
        <h1 className="mr-auto font-serif text-4xl font-bold">Goals</h1>
        <button
          ref={addButton}
          type="button"
          aria-expanded={adding}
          onClick={() => setAdding((v) => !v)}
          className="inline-flex min-h-11 min-w-11 shrink-0 items-center justify-center gap-2 rounded-full border border-border bg-card px-5 text-sm font-bold transition-colors hover:bg-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring max-[359px]:px-0"
        >
          <Plus className="h-4 w-4" aria-hidden="true" />
          <span className="max-[359px]:sr-only">Add goal</span>
        </button>
        <AccountAvatar />
      </header>
      {adding && (
        <div className="lg:max-w-3xl">
          <AddGoal
            onDone={() => {
              setAdding(false);
              // Where the new goal shows, whatever was being looked at.
              setFilter("all");
              setQuery("");
              addButton.current?.focus();
            }}
          />
        </div>
      )}

      <label className="relative block w-full lg:max-w-xl">
        <span className="sr-only">Search goals</span>
        <Search className="absolute left-5 top-1/2 h-5 w-5 -translate-y-1/2 text-muted-foreground" aria-hidden="true" />
        <input
          type="search"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Search goals or people…"
          className="min-h-14 w-full rounded-full border border-border bg-card pl-14 pr-5 text-base shadow-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        />
      </label>

      <div role="tablist" aria-label="Which goals" className="-mx-4 flex gap-2 overflow-x-auto px-4 pb-1">
        {FILTERS.map((f) => (
          <button
            key={f.key}
            role="tab"
            type="button"
            aria-selected={filter === f.key}
            onClick={() => setFilter(f.key)}
            className={cn(
              "min-h-11 shrink-0 rounded-full px-5 text-sm font-bold uppercase tracking-wide transition-colors",
              filter === f.key ? "bg-primary text-primary-foreground" : "border border-border bg-card hover:bg-muted",
            )}
          >
            {f.label}
          </button>
        ))}
      </div>

      {isLoading && <div className="h-48 animate-pulse rounded-[2rem] bg-muted" aria-busy="true" />}
      {error && <InlineErrorFallback message={parseError(error).message} onRetry={() => refetch()} />}

      {data && goals.length === 0 && proposals.length === 0 && !adding && (
        <div className="rounded-[2rem] border border-dashed border-border p-8 text-center">
          <p className="font-serif text-xl font-semibold">No goals yet</p>
          <p className="mt-2 text-sm text-muted-foreground">
            Add one of your own. When your chats or calls with someone point to a goal, Diadi suggests
            it here too. Only you see your goals, unless you bring one into a call.
          </p>
          <Link
            href="/write"
            className="mt-5 inline-flex min-h-12 items-center gap-2 rounded-full bg-primary px-6 font-bold text-primary-foreground hover:bg-secondary"
          >
            <PenLine className="h-5 w-5" aria-hidden="true" />
            Write to someone
          </Link>
        </div>
      )}
      {data && goals.length + proposals.length > 0 && shown.length + proposed.length === 0 && (
        <p className="rounded-[2rem] border border-dashed border-border p-6 text-center text-sm text-muted-foreground">
          No goals match.
        </p>
      )}

      {/* On a laptop: your goals on the left, what Diadi suggests beside them.
          With only one of the two, it keeps a readable width. */}
      <div
        className={cn(
          "grid grid-cols-1 gap-6 lg:items-start lg:gap-x-10",
          shown.length > 0 && proposed.length > 0
            ? "lg:grid-cols-[minmax(0,7fr)_minmax(0,5fr)]"
            : "lg:max-w-3xl",
        )}
      >
        {shown.length > 0 && (
          <div className="min-w-0 space-y-6">
            {next && <NextGoal goal={next} />}
            <ul className="space-y-4" aria-label="Goals">
              {rest.map((goal) => (
                <li key={goal.id}>
                  <GoalCard goal={goal} />
                </li>
              ))}
            </ul>
          </div>
        )}
        <GoalProposals proposals={proposed} />
      </div>
    </div>
  );
}

function NextGoal({ goal }: { goal: GoalItem }) {
  return (
    <section aria-label="Next up" className="rounded-[2rem] bg-foreground p-6 text-background shadow-lg">
      <p className="text-xs font-bold uppercase tracking-widest opacity-70">Next up · {where(goal)}</p>
      <div className="mt-3 flex items-start gap-4">
        <PersonPicture partnerId={goal.partner_id} name={goal.partner_name} className="bg-background text-foreground" />
        <h2 className="min-w-0 flex-1 self-center font-serif text-2xl font-bold [overflow-wrap:anywhere]">
          {goal.partner_name}: {goal.goal}
        </h2>
      </div>
      <Link
        href={goal.open_path}
        className="mt-5 inline-flex min-h-12 items-center gap-2 rounded-full bg-background px-6 text-sm font-bold uppercase tracking-wide text-foreground hover:opacity-90"
      >
        Open call
        <ArrowRight className="h-4 w-4" aria-hidden="true" />
      </Link>
    </section>
  );
}

function GoalCard({ goal }: { goal: GoalItem }) {
  const done = goal.stage === "done";
  return (
    <article
      aria-label={goal.goal}
      className={cn("rounded-[2rem] bg-card p-6 shadow-sm", done && "opacity-70")}
    >
      <p className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted-foreground">
        <span className="flex items-center gap-2 text-sm">
          <PersonPicture partnerId={goal.partner_id} name={goal.partner_name} className="h-9 w-9 text-base" />
          With {goal.partner_name}
        </span>
        <span className="flex items-center gap-1">
          <CalendarDays className="h-3.5 w-3.5" aria-hidden="true" />
          {day(goal.when)}
        </span>
        <span data-testid="goal-progress" className="font-semibold text-foreground">
          {where(goal)}
        </span>
      </p>
      <h2 className={cn("mt-3 font-serif text-2xl font-semibold leading-snug", done && "line-through decoration-1")}>
        <Link
          // A goal you keep opens the person it's with; a call's goal opens the call.
          href={goal.stage === "saved" ? `/partners/${goal.partner_id}` : goal.open_path}
          className="hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">
          {goal.goal}
        </Link>
      </h2>
      {goal.steps.length > 0 && (
        <ul className="mt-4 space-y-1" aria-label={`Steps for ${goal.goal}`}>
          {goal.steps.map((step) => (
            <li key={step.id}>
              <StepBox goal={goal} step={step} />
            </li>
          ))}
        </ul>
      )}
      {goal.stage === "saved" && <SavedGoalActions goal={goal} className="mt-5" />}
    </article>
  );
}

/** Tick a step off, or back on. Both people see the same step. */
function StepBox({ goal, step }: { goal: GoalItem; step: GoalStep }) {
  const queryClient = useQueryClient();
  const ticked = step.status === "done";
  const toggle = useMutation({
    mutationFn: () =>
      postFollowUp(goal.talk_id ?? goal.id, step.id, {
        status: ticked ? "open" : "done",
        ...(goal.invite_token ? { invite_token: goal.invite_token } : {}),
      }),
    onSuccess: async () => {
      queryClient.setQueryData<GoalList>(["goals"], (old) =>
        old
          ? {
              ...old,
              goals: old.goals.map((g) =>
                g.id !== goal.id
                  ? g
                  : {
                      ...g,
                      steps: g.steps.map((s) => (s.id === step.id ? { ...s, status: ticked ? "open" : "done", unheard: false } : s)),
                    },
              ),
            }
          : old,
      );
      await queryClient.invalidateQueries({ queryKey: ["goals"] });
    },
  });
  return (
    <div>
      <button
        type="button"
        role="checkbox"
        aria-checked={ticked}
        disabled={toggle.isPending}
        onClick={() => toggle.mutate()}
        className="flex min-h-11 w-full items-center gap-3 rounded-xl px-2 text-left transition-colors hover:bg-muted/50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
      >
        <span
          className={cn(
            "flex h-5 w-5 shrink-0 items-center justify-center rounded border-2",
            ticked ? "border-muted-foreground/40 bg-muted-foreground/30" : "border-foreground/60",
          )}
          aria-hidden="true"
        >
          {ticked && <Check className="h-3.5 w-3.5 text-background" />}
        </span>
        <span className={cn("text-base", ticked && "text-muted-foreground line-through")}>{step.title}</span>
      </button>
      {step.unheard && <UnheardLabel className="ml-10" />}
      {toggle.error && (
        <p role="alert" className="ml-10 text-sm text-destructive">
          {parseError(toggle.error).message}
        </p>
      )}
    </div>
  );
}
