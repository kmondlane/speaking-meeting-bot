"use client";

import * as React from "react";
import Link from "next/link";
import { CalendarDays, ChevronRight, Clock, Timer } from "lucide-react";
import { PersonPicture } from "@/components/partners/person-picture";
import { cn } from "@/lib/utils";
import type { Talk } from "@/types/talk";
import { getStatusLabel, otherPersonId, otherPersonName, talkHref, talkTitle } from "@/types/talk";

interface ActiveTalkCardProps {
  talk: Talk;
  className?: string;
}

/**
 * StatusBadge: a small tinted pill, as the Stitch "Scheduled" badge.
 */
function StatusBadge({ status }: { status: Talk["status"] }) {
  const isPaused = status === "paused";
  const isInProgress = status === "in_progress";
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-bold ring-1 ring-inset",
        isPaused
          ? "bg-status-warning/10 text-status-warning ring-status-warning/20"
          : "bg-primary/10 text-secondary ring-primary/20"
      )}
    >
      {isInProgress && (
        <span aria-hidden="true" className="h-1.5 w-1.5 rounded-full bg-status-active animate-pulse" />
      )}
      {status === "ready"
        ? "Ready for Facilitation"
        : isInProgress
          ? "Call in Progress"
          : getStatusLabel(status)}
    </span>
  );
}

/** "Today", "Tomorrow" or a short date, and the time, for a scheduled talk. */
function whenParts(iso?: string): { day: string; time: string } | null {
  if (!iso) return null;
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return null;
  const now = new Date();
  const tomorrow = new Date(now);
  tomorrow.setDate(now.getDate() + 1);
  const day =
    date.toDateString() === now.toDateString()
      ? "Today"
      : date.toDateString() === tomorrow.toDateString()
        ? "Tomorrow"
        : date.toLocaleDateString([], { weekday: "short", month: "short", day: "numeric" });
  return { day, time: date.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" }) };
}

/** Both people's initials, overlapping, as the Stitch card's pair of faces. */
function PairAvatars({ talk }: { talk: Talk }) {
  const people = talk.participants.slice(0, 2);
  if (people.length === 0) return null;
  const other = talk.viewerRole === "invitee" ? "creator" : "invitee";
  return (
    <div className="flex shrink-0 -space-x-3 pt-1" aria-hidden="true">
      {people.map((person, index) =>
        person.role === other ? (
          <PersonPicture
            key={person.id}
            partnerId={otherPersonId(talk)}
            name={person.name}
            className="h-10 w-10 bg-primary/20 text-sm ring-2 ring-card"
          />
        ) : (
        <span
          key={person.id}
          className={cn(
            "flex h-10 w-10 items-center justify-center rounded-full font-serif text-sm font-semibold ring-2 ring-card",
            index === 0 ? "bg-[#EDE5D8] text-foreground" : "bg-primary/20 text-secondary"
          )}
        >
          {person.name.trim().charAt(0).toUpperCase() || "?"}
        </span>
        ),
      )}
    </div>
  );
}

/**
 * ActiveTalkCard: the talk that's ready or under way, laid out as the Stitch
 * home hub's "Upcoming" card. A status pill, the talk's name, when and how
 * long, both people, and a link along the bottom.
 */
export function ActiveTalkCard({
  talk,
  className,
}: ActiveTalkCardProps) {
  const isReady = talk.status === "ready";
  const isInProgress = talk.status === "in_progress";
  const isPaused = talk.status === "paused";

  const ctaText = isReady
    ? "Open Call"
    : isInProgress
      ? "Rejoin Call"
      : isPaused
        ? "Resume Call"
        : "View Call";

  // A talk you were invited to opens through its invite link, which shows the
  // meeting link and, afterwards, the summary and follow-ups.
  const invited = talk.viewerRole === "invitee";
  const talkLink = invited
    ? talkHref(talk)
    : isInProgress || isPaused
      ? `/talks/${talk.id}/live`
      : `/talks/${talk.id}`;
  const partnerName = otherPersonName(talk);
  const when = whenParts(talk.scheduledAt);

  return (
    <article
      className={cn("relative overflow-hidden rounded-[20px] bg-card p-5 shadow-card", className)}
    >
      <div className="flex items-start justify-between gap-4">
        <div className="min-w-0 flex-1">
          <div className="mb-3">
            <StatusBadge status={talk.status} />
          </div>
          <h3 className="font-serif text-xl font-bold leading-snug">{talkTitle(talk)}</h3>
          {talk.title && talk.goal ? (
            <p className="mt-1 text-sm font-medium text-muted-foreground line-clamp-2">
              {talk.goal}
            </p>
          ) : partnerName ? (
            <p className="mt-1 text-sm font-medium text-muted-foreground">With {partnerName}</p>
          ) : null}
          <div className="mt-5 flex flex-wrap items-center gap-x-4 gap-y-2 text-sm font-bold text-foreground">
            {when && (
              <>
                <span className="flex items-center gap-1.5">
                  <CalendarDays className="h-[18px] w-[18px] text-primary" aria-hidden="true" />
                  {when.day}
                </span>
                <span className="flex items-center gap-1.5">
                  <Clock className="h-[18px] w-[18px] text-primary" aria-hidden="true" />
                  {when.time}
                </span>
              </>
            )}
            <span className="flex items-center gap-1.5">
              <Timer className="h-[18px] w-[18px] text-primary" aria-hidden="true" />
              {talk.durationMinutes} min
            </span>
          </div>
        </div>
        <PairAvatars talk={talk} />
      </div>
      <div className="mt-5 flex items-center justify-end gap-4 border-t border-border pt-2">
        {/* Details only when the main link goes somewhere else (the live screen) */}
        {!invited && talkLink !== `/talks/${talk.id}` && (
          <Link
            href={`/talks/${talk.id}`}
            className="inline-flex min-h-11 items-center text-sm font-bold text-muted-foreground hover:text-foreground"
          >
            Details
          </Link>
        )}
        <Link
          href={talkLink}
          className="inline-flex min-h-11 items-center gap-1 rounded-md text-sm font-bold text-secondary transition-colors hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2"
        >
          {ctaText}
          <ChevronRight className="h-4 w-4" aria-hidden="true" />
        </Link>
      </div>
    </article>
  );
}
