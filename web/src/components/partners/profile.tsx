"use client";

import * as React from "react";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import {
  FileText,
  Headphones,
  Image as ImageIcon,
  Lightbulb,
  Lock,
  Users,
} from "lucide-react";
import { cn } from "@/lib/utils";
import { Fold } from "@/components/ui/fold";
import { fetchTalkFile, getChatHistory, getPartnerArtifacts, parseError } from "@/lib/api";
import type {
  Artifact,
  HealthStatus,
  PartnerDetail,
  RelationshipHealth,
} from "@/lib/api/types";

/**
 * The partner profile's parts, after the newest Stitch partner profile
 * ("(2)") and its Artifacts screen (partner_profile_david_11). Health stays
 * in words: the ring shows a status, never a percentage.
 */

const RING: Record<HealthStatus, string> = {
  flourishing: "stroke-status-flourishing",
  steady: "stroke-status-active",
  needs_care: "stroke-status-warning",
  strained: "stroke-status-error",
  too_early: "stroke-muted-foreground/40",
  not_shown: "stroke-muted-foreground/40",
};

/** The design's "85% Healthy" ring, holding the status word instead. */
export function HealthRing({ health, children }: { health: RelationshipHealth; children: React.ReactNode }) {
  return (
    <div className="relative flex h-40 w-40 items-center justify-center">
      <svg viewBox="0 0 160 160" className="absolute inset-0" aria-hidden="true">
        <circle cx="80" cy="80" r="74" fill="none" strokeWidth="6" className={RING[health.status]} />
      </svg>
      {children}
      <span
        className={cn(
          "absolute -bottom-3 rounded-full bg-card px-3 py-1 text-xs font-bold uppercase tracking-widest shadow-sm",
          health.status === "too_early" || health.status === "not_shown" ? "text-muted-foreground" : "text-foreground",
        )}
        data-testid="health-word"
      >
        {health.label}
      </span>
    </div>
  );
}

export function daysSince(iso: string): number {
  return Math.floor((Date.now() - new Date(iso).getTime()) / 86_400_000);
}

export function since(iso: string): string {
  const minutes = Math.floor((Date.now() - new Date(iso).getTime()) / 60_000);
  if (minutes < 60) return minutes <= 1 ? "just now" : `${minutes} min ago`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `${hours} h ago`;
  const days = daysSince(iso);
  if (days < 7) return days === 1 ? "yesterday" : `${days} days ago`;
  if (days < 14) return "a week ago";
  if (days < 60) return `${Math.floor(days / 7)} weeks ago`;
  return new Date(iso).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
}

/** The latest you two were in touch that Diadi knows of: a call or a message. */
export function lastContact(
  callAt?: string | null,
  messageAt?: string | null,
): { at: string; by: "call" | "message" } | null {
  const call = callAt ? new Date(callAt).getTime() : 0;
  const message = messageAt ? new Date(messageAt).getTime() : 0;
  if (callAt && call >= message) return { at: callAt, by: "call" };
  return messageAt ? { at: messageAt, by: "message" } : null;
}

/** Your kept WhatsApp chat with someone; polls while a sync is running. */
export function usePartnerHistory(partner: Pick<PartnerDetail, "id" | "source">) {
  return useQuery({
    queryKey: ["chat-history", partner.id],
    queryFn: () => getChatHistory(partner.id),
    enabled: partner.source !== "talk",
    retry: false,
    refetchInterval: (query) => {
      const status = query.state.data?.status;
      if (status === "queued" || status === "reading") return 1500;
      // A live chat changes by itself: look again now and then.
      return query.state.data?.live ? 20_000 : false;
    },
  });
}

/**
 * The design's "AI Insight" card. Until Diadi analyses chats (a later
 * step), it says only what's known for certain: when you last talked, and
 * when the last message was. No "AI" label on facts.
 */
export function InsightCard({ partner, children }: { partner: PartnerDetail; children?: React.ReactNode }) {
  const history = usePartnerHistory(partner).data;
  const lines: string[] = [];
  const wrote = history?.latest_at;
  if (wrote) lines.push(`Your last WhatsApp message was ${since(wrote)}.`);
  if (partner.last_talk_at) {
    const days = daysSince(partner.last_talk_at);
    const call =
      days <= 0
        ? "You had a call today."
        : `It's been ${days === 1 ? "a day" : `${days} days`} since your last call.`;
    // Whichever was last comes first. Never having had a call isn't a gap
    // to point at, so it isn't mentioned.
    if (wrote && wrote > partner.last_talk_at) lines.push(call);
    else lines.unshift(call);
  }
  if (partner.unread_follow_ups > 0) {
    lines.push(
      `${partner.unread_follow_ups} ${partner.unread_follow_ups === 1 ? "follow-up is" : "follow-ups are"} waiting from your calls.`,
    );
  }
  if (lines.length === 0) lines.push(`Nothing from you and ${partner.name} to show here yet.`);

  return (
    <section
      aria-label="Where things stand"
      className="relative overflow-hidden rounded-[2rem] border border-primary/15 bg-card p-6 shadow-[0_8px_30px_rgba(0,0,0,0.06)]"
    >
      <p className="flex items-center gap-2 text-xs font-bold uppercase tracking-widest text-primary">
        <Lightbulb className="h-4 w-4" aria-hidden="true" />
        Where things stand
      </p>
      <p className="mt-3 font-serif text-xl font-semibold leading-snug">{lines[0]}</p>
      {lines.slice(1).map((line) => (
        <p key={line} className="mt-2 text-sm leading-relaxed text-muted-foreground">
          {line}
        </p>
      ))}
      {children && <div className="mt-5">{children}</div>}
    </section>
  );
}

const KIND_ICON = { text: FileText, pdf: FileText, image: ImageIcon, audio: Headphones } as const;
type Filter = "all" | "shared" | "private";

/** One list of files with All / Shared / Private, opened in a new tab. */
export function ArtifactList({ files, emptyText }: { files: Artifact[]; emptyText: string }) {
  const [filter, setFilter] = React.useState<Filter>("all");
  const [error, setError] = React.useState<string | null>(null);
  const shown = files.filter((f) => filter === "all" || f.visibility === filter);

  async function open(file: Artifact) {
    setError(null);
    const tab = window.open("", "_blank");
    try {
      const blob = await fetchTalkFile(file.talk_id, file);
      const url = URL.createObjectURL(blob);
      if (tab) tab.location.href = url;
      else window.location.href = url;
    } catch (err) {
      tab?.close();
      setError(parseError(err).message);
    }
  }

  return (
    <div>
      <div role="tablist" aria-label="Which files" className="flex gap-2">
        {(["all", "shared", "private"] as const).map((key) => (
          <button
            key={key}
            role="tab"
            type="button"
            aria-selected={filter === key}
            onClick={() => setFilter(key)}
            className={cn(
              "min-h-11 rounded-full px-5 text-sm font-bold capitalize transition-colors",
              filter === key ? "bg-foreground text-background" : "bg-muted text-foreground hover:bg-muted/70",
            )}
          >
            {key}
          </button>
        ))}
      </div>
      {shown.length === 0 ? (
        <p className="mt-4 rounded-[2rem] border border-dashed border-border p-5 text-center text-sm text-muted-foreground">
          {files.length === 0 ? emptyText : `No ${filter} files.`}
        </p>
      ) : (
        <ul className="mt-4 space-y-3" aria-label="Files">
          {shown.map((file) => {
            const Icon = KIND_ICON[file.kind] ?? FileText;
            return (
              <li key={file.id}>
                <button
                  type="button"
                  onClick={() => open(file)}
                  className="flex w-full items-center gap-4 rounded-[1.5rem] border border-border/50 bg-card p-4 text-left transition-colors hover:bg-muted/40 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                >
                  <span className="flex h-11 w-11 shrink-0 items-center justify-center rounded-2xl bg-primary/10 text-primary">
                    <Icon className="h-5 w-5" aria-hidden="true" />
                  </span>
                  <span className="min-w-0 flex-1">
                    <span className="block truncate font-semibold">{file.name}</span>
                    <span className="flex items-center gap-1 text-xs text-muted-foreground">
                      {file.visibility === "shared" ? (
                        <>
                          <Users className="h-3.5 w-3.5" aria-hidden="true" />
                          Visible to both · {file.talk_title}
                        </>
                      ) : (
                        <>
                          <Lock className="h-3.5 w-3.5" aria-hidden="true" />
                          Only you · {file.talk_title}
                        </>
                      )}
                    </span>
                  </span>
                </button>
              </li>
            );
          })}
        </ul>
      )}
      {error && (
        <p role="alert" className="mt-3 text-sm text-destructive">
          {error}
        </p>
      )}
    </div>
  );
}

/** The partner page's Files section: files from your talks with them. */
export function PartnerArtifactsSection({ partner }: { partner: PartnerDetail }) {
  const { data } = useQuery({
    queryKey: ["artifacts", partner.id],
    queryFn: () => getPartnerArtifacts(partner.id),
    enabled: partner.talks.length > 0,
  });
  if (partner.talks.length === 0) return null;
  const count = data?.files.length;
  let summary: string | undefined;
  if (count !== undefined) summary = count === 0 ? "None yet" : `${count} ${count === 1 ? "file" : "files"}`;
  return (
    <Fold headingId="artifacts-heading" title="Files" summary={summary}>
      <div className="flex justify-end">
        <Link href="/artifacts" className="inline-flex min-h-11 items-center px-1 text-sm font-bold text-foreground underline underline-offset-4">
          Everyone&apos;s
        </Link>
      </div>
      <ArtifactList
        files={data?.files ?? []}
        emptyText="Files you add to your calls together show up here."
      />
    </Fold>
  );
}
