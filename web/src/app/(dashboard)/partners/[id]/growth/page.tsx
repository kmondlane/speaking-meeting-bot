"use client";

import * as React from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, ArrowRight, CheckCircle2, Compass, Flag, MessagesSquare } from "lucide-react";
import { getPartner } from "@/lib/api";
import type { AnalysisPoint, ChatAnalysis, PartnerDetail } from "@/lib/api/types";
import {
  AnalysisState,
  OnlyYou,
  Sources,
  usePartnerAnalysis,
  useStartTalkWithGoal,
} from "@/components/partners/analysis";

/**
 * The growth path, after the Stitch "AI Growth Path" screen
 * (partner_profile_david_25), with the dyad summary and the proposed goal.
 * Built from your chat alone, for you alone. Left out of the design: the
 * "Based on metrics" badge and "relationship score" (no score exists), and
 * "Start Exercise" (Diadi has talks, not exercises: each step starts one).
 */
export default function GrowthPathPage() {
  const { id } = useParams<{ id: string }>();
  const partner = useQuery({ queryKey: ["partners", id], queryFn: () => getPartner(id) });
  const name = partner.data?.name ?? "them";

  return (
    <div className="mx-auto flex max-w-md flex-col gap-8 p-4 pb-24 md:p-8">
      <header className="flex items-center justify-between">
        <Link
          href={`/partners/${id}`}
          aria-label={`Back to ${name}`}
          className="flex h-11 w-11 items-center justify-center rounded-full bg-card shadow-sm transition-colors hover:bg-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          <ArrowLeft className="h-5 w-5" aria-hidden="true" />
        </Link>
        <span className="h-11 w-11" aria-hidden="true" />
      </header>
      <div className="-mt-6 text-center">
        <h1 className="font-serif text-3xl font-bold">Growth path</h1>
        <p className="mt-1 text-sm text-muted-foreground">For you and {name}</p>
      </div>
      {partner.data && <Path partner={partner.data} />}
    </div>
  );
}

function Path({ partner }: { partner: PartnerDetail }) {
  const { data: analysis } = usePartnerAnalysis(partner);
  if (!analysis) return <div className="h-48 animate-pulse rounded-[2rem] bg-muted" aria-busy="true" />;
  if (analysis.status !== "ready") {
    return (
      <div className="space-y-3 rounded-[2rem] border border-dashed border-border p-6 text-center text-sm text-muted-foreground">
        <AnalysisState partner={partner} analysis={analysis} />
        {(analysis.status === "too_few" || analysis.status === "off" || analysis.status === "no_model") && (
          <p>
            {analysis.status === "too_few"
              ? `There aren't enough messages with ${partner.name} yet to suggest anything.`
              : "Diadi doesn't read chats on this server."}
          </p>
        )}
      </div>
    );
  }
  const empty = !analysis.focus && analysis.next_steps.length === 0 && !analysis.summary && !analysis.proposed_goal;
  return (
    <>
      {analysis.focus && (
        <section aria-labelledby="focus-heading" className="space-y-3">
          <div className="flex items-center justify-between">
            <h2 id="focus-heading" className="text-xs font-bold uppercase tracking-widest text-muted-foreground">
              Focus for now
            </h2>
            <span className="rounded-full bg-primary/10 px-3 py-1 text-xs font-semibold text-secondary">
              From your messages
            </span>
          </div>
          <div className="rounded-[2rem] border border-primary/15 bg-card p-6 shadow-[0_8px_30px_rgba(0,0,0,0.06)]">
            <div className="flex gap-4">
              <span className="flex h-12 w-12 shrink-0 items-center justify-center rounded-full bg-primary text-primary-foreground">
                <Compass className="h-6 w-6" aria-hidden="true" />
              </span>
              <div className="min-w-0">
                <p className="font-serif text-xl font-bold">{analysis.focus.title}</p>
                <p className="mt-2 text-sm leading-relaxed text-muted-foreground">{analysis.focus.text}</p>
                <Sources point={analysis.focus} analysis={analysis} name={partner.name} className="mt-1" />
              </div>
            </div>
          </div>
        </section>
      )}

      {analysis.next_steps.length > 0 && (
        <section aria-labelledby="steps-heading" className="space-y-4">
          <h2 id="steps-heading" className="font-serif text-2xl font-bold">
            Next steps
          </h2>
          {analysis.next_steps.map((step, i) => (
            <Step key={step.title ?? i} step={step} analysis={analysis} partner={partner} primary={i === 0} />
          ))}
        </section>
      )}

      {analysis.summary && (
        <section aria-labelledby="summary-heading" className="space-y-3">
          <h2 id="summary-heading" className="font-serif text-2xl font-bold">
            The two of you
          </h2>
          <blockquote className="rounded-[2rem] bg-card p-6 font-serif text-lg leading-relaxed shadow-sm">
            <MessagesSquare className="mb-2 h-5 w-5 text-primary" aria-hidden="true" />
            {analysis.summary.text}
          </blockquote>
          <Sources point={analysis.summary} analysis={analysis} name={partner.name} />
        </section>
      )}

      {analysis.proposed_goal && <ProposedGoal goal={analysis.proposed_goal} analysis={analysis} partner={partner} />}

      {empty && (
        <p className="rounded-[2rem] border border-dashed border-border p-6 text-center text-sm text-muted-foreground">
          Diadi didn&apos;t find anything to suggest from your messages with {partner.name} yet.
        </p>
      )}
      <OnlyYou name={partner.name} analysis={analysis} />
    </>
  );
}

function Step({
  step,
  analysis,
  partner,
  primary,
}: {
  step: AnalysisPoint;
  analysis: ChatAnalysis;
  partner: PartnerDetail;
  primary: boolean;
}) {
  const start = useStartTalkWithGoal(partner.id);
  return (
    <article className="rounded-[2rem] bg-card p-6 shadow-sm" aria-label={step.title ?? "Next step"}>
      <h3 className="font-serif text-xl font-bold">{step.title}</h3>
      {step.why && (
        <p className="mt-4 flex gap-2 rounded-2xl bg-muted/60 p-4 text-sm text-muted-foreground">
          <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-primary" aria-hidden="true" />
          <span>
            <span className="font-bold text-foreground">Why: </span>
            {step.why}
          </span>
        </p>
      )}
      <Sources point={step} analysis={analysis} name={partner.name} className="mt-1" />
      <button
        type="button"
        onClick={() => start(step.goal)}
        className={
          primary
            ? "mt-3 flex min-h-12 w-full items-center justify-center gap-2 rounded-full bg-primary text-base font-bold text-primary-foreground shadow-md transition-colors hover:bg-secondary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
            : "mt-3 flex min-h-12 w-full items-center justify-center gap-2 rounded-full border border-border bg-card text-base font-bold transition-colors hover:bg-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        }
      >
        Start a talk about this
        {primary && <ArrowRight className="h-5 w-5" aria-hidden="true" />}
      </button>
    </article>
  );
}

function ProposedGoal({
  goal,
  analysis,
  partner,
}: {
  goal: AnalysisPoint;
  analysis: ChatAnalysis;
  partner: PartnerDetail;
}) {
  const start = useStartTalkWithGoal(partner.id);
  return (
    <section aria-labelledby="goal-heading" className="space-y-3">
      <h2 id="goal-heading" className="font-serif text-2xl font-bold">
        A goal to propose
      </h2>
      <div className="rounded-[2rem] border border-primary/15 bg-card p-6 shadow-sm">
        <p className="flex items-start gap-3 font-serif text-xl font-semibold">
          <Flag className="mt-1 h-5 w-5 shrink-0 text-primary" aria-hidden="true" />
          {goal.goal}
        </p>
        {goal.why && <p className="mt-2 text-sm text-muted-foreground">{goal.why}</p>}
        <Sources point={goal} analysis={analysis} name={partner.name} className="mt-1" />
        <button
          type="button"
          onClick={() => start(goal.goal)}
          className="mt-3 flex min-h-12 w-full items-center justify-center gap-2 rounded-full bg-foreground text-base font-bold text-background transition-transform hover:scale-[1.01] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          Adopt this goal
          <ArrowRight className="h-5 w-5" aria-hidden="true" />
        </button>
        <p className="mt-2 text-center text-xs text-muted-foreground">
          It starts a talk with this goal. You can change it before {partner.name} sees anything.
        </p>
      </div>
    </section>
  );
}
