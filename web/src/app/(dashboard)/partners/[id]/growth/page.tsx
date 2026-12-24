"use client";

import * as React from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { PersonPicture } from "@/components/partners/person-picture";
import { ArrowLeft, CheckCircle2, Compass, Flag, MessagesSquare } from "lucide-react";
import { getPartner } from "@/lib/api";
import type { AnalysisPoint, ChatAnalysis, PartnerDetail } from "@/lib/api/types";
import {
  AnalysisState,
  OnlyYou,
  Sources,
  usePartnerAnalysis,
} from "@/components/partners/analysis";
import { WriteOrCall } from "@/components/partners/write-or-call";

/**
 * The growth path, after the Stitch "AI Growth Path" screen
 * (partner_profile_david_25), with the dyad summary and the proposed goal.
 * Built from your chat alone, for you alone. Left out of the design: the
 * "Based on metrics" badge and "relationship score" (no score exists), and
 * "Start Exercise" (Diadi has no exercises: each step is a message to write,
 * or a call to plan when the read says it needs one).
 */
export default function GrowthPathPage() {
  const { id } = useParams<{ id: string }>();
  const partner = useQuery({ queryKey: ["partners", id], queryFn: () => getPartner(id) });
  const name = partner.data?.name ?? "them";

  return (
    <div className="page page-narrow flex flex-col gap-8">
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
        {partner.data && (
          <PersonPicture partnerId={id} name={name} className="mb-3 h-16 w-16 text-2xl shadow-card ring-2 ring-card" />
        )}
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
        {(analysis.status === "off" || analysis.status === "no_model") && (
          <p>Diadi doesn&apos;t read chats on this server.</p>
        )}
        {analysis.status === "too_few" && !analysis.early && (
          <p>There are no messages with {partner.name} to read yet.</p>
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
            <Step key={step.title ?? i} step={step} analysis={analysis} partner={partner} />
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

      <AnalysisState partner={partner} analysis={analysis} />

      {empty && ((!analysis.early && !analysis.uncovered) || analysis.safety) && (
        <p className="rounded-[2rem] border border-dashed border-border p-6 text-center text-sm text-muted-foreground">
          Diadi didn&apos;t find anything to suggest from your messages with {partner.name} yet.
        </p>
      )}
      {!empty && <OnlyYou name={partner.name} analysis={analysis} />}
    </>
  );
}

function Step({
  step,
  analysis,
  partner,
}: {
  step: AnalysisPoint;
  analysis: ChatAnalysis;
  partner: PartnerDetail;
}) {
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
      <WriteOrCall partner={partner} about={step.goal} way={step.way} either={analysis.safety} className="mt-3" />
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
  return (
    <section aria-labelledby="goal-heading" className="space-y-3">
      <h2 id="goal-heading" className="font-serif text-2xl font-bold">
        A goal for the two of you
      </h2>
      <div className="rounded-[2rem] border border-primary/15 bg-card p-6 shadow-sm">
        <p className="flex items-start gap-3 font-serif text-xl font-semibold">
          <Flag className="mt-1 h-5 w-5 shrink-0 text-primary" aria-hidden="true" />
          {goal.goal}
        </p>
        {goal.why && <p className="mt-2 text-sm text-muted-foreground">{goal.why}</p>}
        <Sources point={goal} analysis={analysis} name={partner.name} className="mt-1" />
        <WriteOrCall partner={partner} about={goal.goal} way={goal.way} either={analysis.safety} className="mt-3" />
        <p className="mt-2 text-center text-xs text-muted-foreground">
          Only you see this goal. It stays yours unless you bring it into a call.
        </p>
      </div>
    </section>
  );
}
