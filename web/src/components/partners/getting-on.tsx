"use client";

import * as React from "react";
import { CircleDashed, Feather, MessageCircle, Sprout, type LucideIcon } from "lucide-react";
import type { ChatAnalysis, GettingOnPoint, PartnerDetail } from "@/lib/api/types";
import { Evidence, PutAway, ShowAll, type Away } from "./keep-parts";

const SHOWN = 4;

const KINDS: Record<GettingOnPoint["kind"], { label: string; icon: LucideIcon }> = {
  careful: { label: "Take care with", icon: Feather },
  works: { label: "Goes down well", icon: Sprout },
  reach: { label: "Staying in touch", icon: MessageCircle },
  open: { label: "Still open", icon: CircleDashed },
};
const ORDER = Object.keys(KINDS) as GettingOnPoint["kind"][];

/**
 * What can help you get on with someone, from your chat, gathered by kind.
 * Their own words sit under each point, with the day they wrote them, so you
 * can judge for yourself whether it holds and whether it still does.
 */
export function GettingOn({
  partner,
  analysis,
  onAway,
}: {
  partner: PartnerDetail;
  analysis: ChatAnalysis;
  onAway: (away: Away) => void;
}) {
  const [all, setAll] = React.useState(false);
  const sorted = [...analysis.getting_on].sort((a, b) => ORDER.indexOf(a.kind) - ORDER.indexOf(b.kind));
  if (sorted.length === 0) return null;
  const shown = all ? sorted : sorted.slice(0, SHOWN);
  return (
    <section aria-labelledby="getting-on-heading">
      <h3 id="getting-on-heading" className="text-lg font-semibold">
        Getting on with {partner.name}
      </h3>
      <div className="mt-1 divide-y divide-border/60">
        {ORDER.map((kind) => {
          const points = shown.filter((point) => point.kind === kind);
          if (points.length === 0) return null;
          const { label, icon: Icon } = KINDS[kind];
          return (
            <div key={kind} className="grid gap-x-6 gap-y-2 py-5 last:pb-0 sm:grid-cols-[9.5rem_minmax(0,1fr)]">
              <h4
                id={`getting-on-${kind}`}
                className="flex items-center gap-2 self-start font-sans text-sm font-semibold text-secondary sm:pt-0.5"
              >
                <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
                {label}
              </h4>
              <ul aria-labelledby={`getting-on-${kind}`} className="space-y-5">
                {points.map((point) => (
                  <li key={point.id} className="flex items-start gap-2">
                    <div className="min-w-0 flex-1">
                      <p className="text-pretty font-medium leading-snug [overflow-wrap:anywhere]">{point.text}</p>
                      <Evidence cites={point.cites} analysis={analysis} name={partner.name} />
                    </div>
                    <PutAway partnerId={partner.id} id={point.id} words={point.text} onAway={onAway} />
                  </li>
                ))}
              </ul>
            </div>
          );
        })}
      </div>
      <ShowAll all={all} total={sorted.length} shown={SHOWN} onToggle={() => setAll((v) => !v)} />
    </section>
  );
}
