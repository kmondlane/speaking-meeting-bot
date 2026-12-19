"use client";

import * as React from "react";
import Link from "next/link";
import { ArrowRight, Lock, PenLine, Phone } from "lucide-react";
import { HealthBadge, PartnerAvatar } from "@/components/partners";
import { useStartTalkWithGoal } from "@/components/partners/analysis";
import { lastContact, since } from "@/components/partners/profile";
import { WriteOrCall } from "@/components/partners/write-or-call";
import { callWarranted, suggestionAction, writePath } from "@/components/write/suggestions";
import type { ChatGlance, HealthStatus, PartnerSummary } from "@/lib/api/types";
import { SearchBar } from "./search-bar";

/** Pairs that need care come first, then people with something to answer;
 * otherwise the order the list came in. */
const ATTENTION: Record<HealthStatus, number> = {
  strained: 0,
  needs_care: 1,
  steady: 2,
  too_early: 2,
};

export const PEOPLE_ON_HOME = 6;

export function byAttention(
  partners: PartnerSummary[],
  glances: Record<string, ChatGlance> = {},
): PartnerSummary[] {
  const waiting = (partner: PartnerSummary) =>
    Number(partner.unread_follow_ups > 0) * 2 + Number(Boolean(glances[partner.id]?.suggestion));
  return partners
    .map((partner, index) => ({ partner, index }))
    .sort(
      (a, b) =>
        ATTENTION[a.partner.health.status] - ATTENTION[b.partner.health.status] ||
        waiting(b.partner) - waiting(a.partner) ||
        a.index - b.index,
    )
    .map(({ partner }) => partner);
}

/**
 * The home screen's main list: each person with how the two of you are
 * doing (in words), when you were last in touch, what Diadi noticed in your
 * chat (only you see that line), and what to do next: write to them, or plan
 * a call when what's open needs one.
 * Laid out after the Stitch "Conversations" list (session_setup_identity_5).
 */
export function PeopleList({
  partners,
  glances,
}: {
  partners: PartnerSummary[];
  glances: Record<string, ChatGlance>;
}) {
  const [search, setSearch] = React.useState("");
  const words = search.trim().toLowerCase();
  const ordered = byAttention(partners, glances);
  const shown = words
    ? ordered.filter((partner) =>
        [partner.name, partner.relationship_context, ...partner.tags].some((text) =>
          text.toLowerCase().includes(words),
        ),
      )
    : ordered.slice(0, PEOPLE_ON_HOME);
  return (
    <section aria-labelledby="your-people-title">
      <div className="mb-4 flex items-baseline justify-between">
        <h2
          id="your-people-title"
          className="font-sans text-xs font-bold uppercase tracking-[0.15em] text-muted-foreground"
        >
          Your people
        </h2>
        <Link
          href="/partners/new"
          className="-my-3 inline-flex min-h-11 items-center px-1 text-sm font-semibold text-secondary hover:underline"
        >
          Add someone
        </Link>
      </div>
      {partners.length > 1 && (
        <SearchBar
          value={search}
          onChange={setSearch}
          placeholder="Search people"
          className="mb-4"
        />
      )}
      {words && shown.length === 0 && (
        <p className="text-sm text-muted-foreground" data-testid="no-search-results">
          Nobody matches &ldquo;{search.trim()}&rdquo;.
        </p>
      )}
      <ul className="space-y-4">
        {shown.map((partner) => (
          <PersonCard key={partner.id} partner={partner} glance={glances[partner.id]} />
        ))}
      </ul>
      {!words && ordered.length > shown.length && (
        <Link
          href="/partners"
          className="mt-4 inline-flex min-h-11 items-center gap-1.5 text-sm font-semibold text-secondary hover:underline"
        >
          See all {ordered.length} people
          <ArrowRight className="h-4 w-4" aria-hidden="true" />
        </Link>
      )}
    </section>
  );
}

/** When you were last in touch, and how. Who they are to you sits under their name. */
function facts(partner: PartnerSummary, glance?: ChatGlance): string {
  const contact = lastContact(partner.last_talk_at, glance?.newest_at);
  return contact ? `Last contact ${since(contact.at)} (${contact.by})` : "";
}

function PersonCard({ partner, glance }: { partner: PartnerSummary; glance?: ChatGlance }) {
  const startTalk = useStartTalkWithGoal(partner.id);
  const page = `/partners/${partner.id}`;
  const notes = partner.unread_follow_ups;
  const concern =
    partner.health.status === "strained" || partner.health.status === "needs_care"
      ? partner.health.reasons.find((reason) => reason.tone === "concern")
      : undefined;
  const suggestion = glance?.suggestion;
  const step = suggestion ? null : glance?.next_step;
  const known = facts(partner, glance);
  const cta =
    "inline-flex min-h-11 items-center gap-1.5 rounded-full bg-primary/10 px-4 text-sm font-semibold text-secondary transition-colors hover:bg-primary/20 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring";

  return (
    <li
      className="rounded-[24px] bg-card p-5 shadow-card"
      data-testid={`person-${partner.name}`}
    >
      <Link
        href={page}
        className="flex items-center gap-4 rounded-2xl focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2"
      >
        <PartnerAvatar
          partnerId={partner.id}
          name={partner.name}
          hasPhoto={partner.has_photo}
          className="h-14 w-14 shrink-0 text-xl shadow-card ring-2 ring-card"
        />
        <span className="min-w-0 flex-1">
          <span className="block truncate font-serif text-xl font-semibold">{partner.name}</span>
          {partner.tags[0] && (
            <span className="mt-0.5 block truncate text-sm text-muted-foreground">
              {partner.tags[0]}
            </span>
          )}
        </span>
        {/* How your calls have gone. Calls are rare, so for most people there is
            nothing to say yet, and the card says nothing rather than "too early". */}
        {partner.health.status !== "too_early" && (
          <HealthBadge health={partner.health} className="shrink-0" />
        )}
      </Link>
      {known && <p className="mt-3 text-xs font-medium text-muted-foreground">{known}</p>}

      {concern && <p className="mt-3 text-sm leading-relaxed">{concern.message}</p>}

      {glance?.read === "reading" && !glance.insight && (
        <p
          className="mt-3 flex items-center gap-2 text-sm text-muted-foreground"
          role="status"
          data-testid="person-reading"
        >
          <span aria-hidden="true" className="h-2 w-2 animate-pulse rounded-full bg-primary" />
          Diadi is reading your chat…
        </p>
      )}
      {suggestion && (
        <div className="mt-3" data-testid="person-suggestion">
          <p className="font-serif text-base leading-snug">{suggestion.reason}</p>
          <p className="mt-1.5 flex items-center gap-1.5 text-xs text-muted-foreground">
            <Lock className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
            From your WhatsApp chat. Only you see this.
          </p>
        </div>
      )}
      {glance?.insight && !suggestion && (
        <div className="mt-3" data-testid="person-insight">
          <p className="font-serif text-base leading-snug">{glance.insight}</p>
          <p className="mt-1.5 flex items-center gap-1.5 text-xs text-muted-foreground">
            <Lock className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
            From your WhatsApp chat. Only you see this.
          </p>
        </div>
      )}

      {step && notes === 0 && (
        <p className="mt-3 text-sm">
          <span className="text-muted-foreground">Next: </span>
          <span className="font-semibold">{step.title}</span>
        </p>
      )}

      <div className="mt-4 flex flex-wrap items-center gap-2">
        {notes > 0 ? (
          <Link href={page} className={cta}>
            Read {notes} new {notes === 1 ? "note" : "notes"}
            <ArrowRight className="h-4 w-4" aria-hidden="true" />
          </Link>
        ) : suggestion ? (
          <>
            <Link href={writePath(partner.id, suggestion.id)} className={cta}>
              <PenLine className="h-4 w-4" aria-hidden="true" />
              {suggestionAction(suggestion.kind, partner.name)}
            </Link>
            {callWarranted(suggestion.kind) && (
              <button
                type="button"
                className={cta}
                onClick={() => startTalk(glance?.next_step?.goal ?? null)}
              >
                <Phone className="h-4 w-4" aria-hidden="true" />
                Plan a call
              </button>
            )}
          </>
        ) : (
          <WriteOrCall partner={partner} about={step?.goal} way={step?.way} either={glance?.safety} small />
        )}
      </div>
    </li>
  );
}
