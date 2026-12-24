"use client";

import * as React from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Lock } from "lucide-react";
import { listPartnerNotes, parseError, unhideKeepInMind } from "@/lib/api";
import type { ChatAnalysis, KeepInMindDate, PartnerDetail } from "@/lib/api/types";
import { Fold } from "@/components/ui/fold";
import { usePartnerAnalysis } from "./analysis";
import { GettingOn } from "./getting-on";
import { Evidence, PutAway, ShowAll, TEXT_BUTTON, type Away } from "./keep-parts";
import { Yours, notesKey } from "./keep-yours";

const FACTS_SHOWN = 5;

/** The next time a date comes: itself, or this year's or next year's day for a
 * yearly one. Null once it has passed. By the reader's own calendar. */
export function nextTime({ date, yearly }: Pick<KeepInMindDate, "date" | "yearly">, today: Date): Date | null {
  const [year = 0, month = 1, day = 1] = date.split("-").map(Number);
  if (!yearly) {
    const when = new Date(year, month - 1, day);
    return when >= today ? when : null;
  }
  const inYear = (y: number) => {
    // 29 February is kept on the 28th in other years.
    const last = new Date(y, month, 0).getDate();
    return new Date(y, month - 1, Math.min(day, last));
  };
  const thisYear = inYear(today.getFullYear());
  return thisYear >= today ? thisYear : inYear(today.getFullYear() + 1);
}

/** How far off a day is, in the words someone would use. */
function howFar(when: Date, today: Date): string {
  const days = Math.round((when.getTime() - today.getTime()) / 86_400_000);
  if (days === 0) return "today";
  if (days === 1) return "tomorrow";
  if (days < 14) return `in ${days} days`;
  if (days < 60) return `in ${Math.round(days / 7)} weeks`;
  return `in ${Math.round(days / 30.4)} months`;
}

/**
 * What's worth remembering about someone. Dates first, the soonest leading;
 * then what helps in getting on with them (./getting-on.tsx), what they said
 * about themselves, and your own notes and links (./keep-yours.tsx). What
 * comes from the chat shows the message it rests on and can be put away; what
 * may not be shown at all is settled on the server (core/keep_rules.py).
 * With no chat and no notes it only offers a place to write. Only you see it,
 * and it never goes into a call.
 */
export function KeepInMind({ partner }: { partner: PartnerDetail }) {
  const query = usePartnerAnalysis(partner);
  const analysis = query.data?.status === "ready" ? query.data : null;
  const notes = useQuery({
    queryKey: notesKey(partner.id),
    queryFn: () => listPartnerNotes(partner.id),
    enabled: partner.source !== "talk",
    retry: false,
  });
  const [putAway, setPutAway] = React.useState<Away | null>(null);

  // Someone known only from calls has no page of yours to write on.
  if (partner.source === "talk") return null;
  return (
    <Fold
      headingId="keep-in-mind-heading"
      title="Keep in mind"
      summary={query.isLoading || notes.isLoading ? undefined : keptLine(analysis, notes.data?.notes.length)}
      attention={!!notes.error}
      bodyClassName="rounded-[1.5rem] bg-card p-5 shadow-sm md:p-6"
    >
      <p className="flex items-start gap-1.5 text-sm text-muted-foreground">
        <Lock className="mt-[3px] h-3.5 w-3.5 shrink-0" aria-hidden="true" />
        Only you see this. It&apos;s never brought into a call.
      </p>
      {putAway && <UndoAway key={putAway.id} partner={partner} gone={putAway} onDone={() => setPutAway(null)} />}
      <div className="mt-7 space-y-9">
        {query.isLoading && (
          <div role="status" aria-label="Loading what to keep in mind" className="space-y-3">
            <div className="h-5 w-2/5 animate-pulse rounded bg-muted motion-reduce:animate-none" />
            <div className="h-4 w-4/5 animate-pulse rounded bg-muted motion-reduce:animate-none" />
            <div className="h-4 w-3/5 animate-pulse rounded bg-muted motion-reduce:animate-none" />
          </div>
        )}
        {analysis && (
          <>
            <Dates partner={partner} analysis={analysis} onAway={setPutAway} />
            <GettingOn partner={partner} analysis={analysis} onAway={setPutAway} />
            <Facts partner={partner} analysis={analysis} onAway={setPutAway} />
          </>
        )}
        {notes.error && (
          <p role="alert" className="text-sm text-destructive">
            {parseError(notes.error).message}
          </p>
        )}
        {notes.data && <Yours partner={partner} notes={notes.data.notes} />}
      </div>
    </Fold>
  );
}

/** The folded line: counts of what's already loaded. */
function keptLine(analysis: ChatAnalysis | null, notes = 0): string {
  const now = new Date();
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  const dates = analysis ? analysis.dates.filter((d) => nextTime(d, today)).length : 0;
  const points = analysis ? analysis.keep_in_mind.length + analysis.getting_on.length : 0;
  const parts = [
    dates && `${dates} ${dates === 1 ? "date" : "dates"}`,
    points && `${points} from your chat`,
    notes && `${notes} of your own`,
  ].filter(Boolean);
  return parts.length > 0 ? parts.join(" · ") : "Your own notes and links";
}

interface FromChat {
  partner: PartnerDetail;
  analysis: ChatAnalysis;
  onAway: (away: Away) => void;
}

function Dates({ partner, analysis, onAway }: FromChat) {
  const now = new Date();
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  const dates = analysis.dates
    .flatMap((point) => {
      const when = nextTime(point, today);
      return when ? [{ point, when }] : [];
    })
    .sort((a, b) => a.when.getTime() - b.when.getTime());
  if (dates.length === 0) return null;
  return (
    <section aria-labelledby="dates-heading">
      <h3 id="dates-heading" className="text-lg font-semibold">
        Coming up
      </h3>
      <ul className="mt-4 space-y-5" aria-label="Dates">
        {dates.map(({ point, when }) => (
          <li key={point.id} className="flex items-start gap-4">
            <p
              aria-hidden="true"
              className="flex w-14 shrink-0 flex-col items-center rounded-xl bg-primary/10 py-2 text-secondary"
            >
              <span className="text-xs font-semibold">{when.toLocaleDateString(undefined, { month: "short" })}</span>
              <span className="font-serif text-2xl font-semibold leading-none tabular-nums">{when.getDate()}</span>
            </p>
            <div className="min-w-0 flex-1">
              <p className="text-pretty font-medium leading-snug [overflow-wrap:anywhere]">{point.title}</p>
              <p className="mt-0.5 text-sm" data-testid="date-when">
                {when.toLocaleDateString(undefined, {
                  weekday: "long",
                  day: "numeric",
                  month: "long",
                  ...(when.getFullYear() === today.getFullYear() ? {} : { year: "numeric" }),
                })}
                , {howFar(when, today)}
                {point.yearly && ", every year"}
              </p>
              <Evidence cites={point.cites} analysis={analysis} name={partner.name} />
            </div>
            <PutAway partnerId={partner.id} id={point.id} words={point.title} onAway={onAway} />
          </li>
        ))}
      </ul>
    </section>
  );
}

function Facts({ partner, analysis, onAway }: FromChat) {
  const [all, setAll] = React.useState(false);
  const facts = analysis.keep_in_mind;
  if (facts.length === 0) return null;
  return (
    <section aria-labelledby="facts-heading">
      <h3 id="facts-heading" className="text-lg font-semibold">
        About {partner.name}
      </h3>
      <ul className="mt-1 divide-y divide-border/60" aria-labelledby="facts-heading">
        {(all ? facts : facts.slice(0, FACTS_SHOWN)).map((fact) => (
          <li key={fact.id} className="flex items-start gap-2 py-4 last:pb-0">
            <div className="min-w-0 flex-1">
              <p className="text-pretty font-medium leading-snug [overflow-wrap:anywhere]">{fact.text}</p>
              <Evidence cites={fact.cites} analysis={analysis} name={partner.name} />
            </div>
            <PutAway partnerId={partner.id} id={fact.id} words={fact.text} onAway={onAway} />
          </li>
        ))}
      </ul>
      <ShowAll all={all} total={facts.length} shown={FACTS_SHOWN} onToggle={() => setAll((v) => !v)} />
    </section>
  );
}

/** Says what was just put away, and takes it back. */
function UndoAway({ partner, gone, onDone }: { partner: PartnerDetail; gone: Away; onDone: () => void }) {
  const queryClient = useQueryClient();
  const undo = useMutation({
    mutationFn: () => unhideKeepInMind(partner.id, gone.id),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["analysis", partner.id] });
      onDone();
    },
  });
  return (
    <div role="status" className="mt-4 flex flex-wrap items-center gap-x-4 rounded-2xl bg-muted/70 px-4 text-sm">
      <p className="min-w-0 flex-1 basis-48 py-2.5 [overflow-wrap:anywhere]">Put away: {gone.words}</p>
      <button type="button" disabled={undo.isPending} onClick={() => undo.mutate()} className={TEXT_BUTTON}>
        Undo
      </button>
      {undo.error && <p className="basis-full pb-2.5 text-destructive">{parseError(undo.error).message}</p>}
    </div>
  );
}
