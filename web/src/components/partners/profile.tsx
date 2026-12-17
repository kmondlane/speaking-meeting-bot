"use client";

import * as React from "react";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import {
  ArrowRight,
  ChevronRight,
  FileText,
  Headphones,
  Image as ImageIcon,
  Lightbulb,
  Lock,
  MessageCircle,
  MessagesSquare,
  Users,
} from "lucide-react";
import { cn } from "@/lib/utils";
import { fetchTalkFile, getChatHistory, getPartnerArtifacts, parseError } from "@/lib/api";
import type {
  Artifact,
  ChatHistory,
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
  steady: "stroke-status-active",
  needs_care: "stroke-status-warning",
  strained: "stroke-status-error",
  too_early: "stroke-muted-foreground/40",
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
          health.status === "too_early" ? "text-muted-foreground" : "text-foreground",
        )}
        data-testid="health-word"
      >
        {health.label}
      </span>
    </div>
  );
}

function daysSince(iso: string): number {
  return Math.floor((Date.now() - new Date(iso).getTime()) / 86_400_000);
}

function since(iso: string): string {
  const minutes = Math.floor((Date.now() - new Date(iso).getTime()) / 60_000);
  if (minutes < 60) return minutes <= 1 ? "just now" : `${minutes} min ago`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `${hours} h ago`;
  const days = daysSince(iso);
  if (days < 7) return days === 1 ? "yesterday" : `${days} days ago`;
  if (days < 60) return `${Math.floor(days / 7)} weeks ago`;
  return new Date(iso).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
}

function usePartnerHistory(partner: PartnerDetail) {
  return useQuery({
    queryKey: ["chat-history", partner.id],
    queryFn: () => getChatHistory(partner.id),
    enabled: partner.source !== "talk",
    retry: false,
  });
}

/**
 * The design's "AI Insight" card. Until Diadi analyses chats (a later
 * step), it says only what's known for certain: when you last talked, and
 * when the last message was. No "AI" label on facts.
 */
export function InsightCard({ partner }: { partner: PartnerDetail }) {
  const history = usePartnerHistory(partner).data;
  const lines: string[] = [];
  if (partner.last_talk_at) {
    const days = daysSince(partner.last_talk_at);
    lines.push(
      days <= 0
        ? "You had a talk today."
        : `It's been ${days === 1 ? "a day" : `${days} days`} since your last talk.`,
    );
  } else {
    lines.push(`You haven't had a talk with ${partner.name} yet.`);
  }
  if (partner.unread_follow_ups > 0) {
    lines.push(
      `${partner.unread_follow_ups} ${partner.unread_follow_ups === 1 ? "follow-up is" : "follow-ups are"} waiting from your talks.`,
    );
  }
  if (history?.latest_at) lines.push(`Your last WhatsApp message was ${since(history.latest_at)}.`);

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
      <Link
        href={`/talks/new?partner=${encodeURIComponent(partner.id)}`}
        className="mt-5 flex min-h-12 items-center justify-between rounded-full bg-foreground px-6 text-base font-bold text-background transition-transform hover:scale-[1.01] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2"
      >
        Start a talk
        <ArrowRight className="h-5 w-5" aria-hidden="true" />
      </Link>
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

/** The partner page's Artifacts section: files from your talks with them. */
export function PartnerArtifactsSection({ partner }: { partner: PartnerDetail }) {
  const { data } = useQuery({
    queryKey: ["artifacts", partner.id],
    queryFn: () => getPartnerArtifacts(partner.id),
    enabled: partner.talk_count > 0,
  });
  if (partner.talk_count === 0) return null;
  return (
    <section aria-labelledby="artifacts-heading" className="space-y-3">
      <div className="flex items-baseline justify-between">
        <h2 id="artifacts-heading" className="font-serif text-2xl font-bold">
          Artifacts
        </h2>
        <Link href="/artifacts" className="-my-3 inline-flex min-h-11 items-center px-1 text-sm font-bold text-foreground underline underline-offset-4">
          Everyone&apos;s
        </Link>
      </div>
      <ArtifactList
        files={data?.files ?? []}
        emptyText="Files you add to your talks together show up here."
      />
    </section>
  );
}

/** The design's Contact list: WhatsApp (yours alone) and Diadi talks. */
export function ContactSection({ partner }: { partner: PartnerDetail }) {
  const history = usePartnerHistory(partner).data;
  const rows: React.ReactNode[] = [];
  if (history && history.messages > 0) rows.push(<WhatsAppRow key="wa" partner={partner} history={history} />);
  rows.push(
    <ContactRow
      key="talks"
      href="#talks"
      icon={<MessagesSquare className="h-5 w-5" aria-hidden="true" />}
      title="Diadi talks"
      when={partner.last_talk_at ? since(partner.last_talk_at) : null}
      line={
        partner.talk_count === 0
          ? "No talks yet"
          : `${partner.talk_count} ${partner.talk_count === 1 ? "talk" : "talks"} together`
      }
    />,
  );
  return (
    <section aria-labelledby="contact-heading" className="space-y-3">
      <h2 id="contact-heading" className="font-serif text-2xl font-bold">
        Contact
      </h2>
      <ul className="space-y-3">{rows}</ul>
    </section>
  );
}

function WhatsAppRow({ partner, history }: { partner: PartnerDetail; history: ChatHistory }) {
  const who = history.latest_from_me ? "You" : partner.name;
  return (
    <ContactRow
      href={`/partners/${partner.id}/history`}
      icon={<MessageCircle className="h-5 w-5" aria-hidden="true" />}
      title="WhatsApp"
      when={history.latest_at ? since(history.latest_at) : null}
      line={`${history.messages.toLocaleString()} kept · ${who}: ${history.latest_text ?? ""}`}
    />
  );
}

function ContactRow({
  href,
  icon,
  title,
  when,
  line,
}: {
  href: string;
  icon: React.ReactNode;
  title: string;
  when: string | null;
  line: string;
}) {
  return (
    <li>
      <Link
        href={href}
        className="flex items-center gap-4 rounded-[1.5rem] border border-border/50 bg-card p-4 transition-colors hover:bg-muted/40 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
      >
        <span className="flex h-11 w-11 shrink-0 items-center justify-center rounded-full bg-primary/10 text-primary">
          {icon}
        </span>
        <span className="min-w-0 flex-1">
          <span className="flex items-baseline justify-between gap-2">
            <span className="font-semibold">{title}</span>
            {when && <span className="shrink-0 text-xs text-muted-foreground">{when}</span>}
          </span>
          <span className="block truncate text-sm text-muted-foreground">{line}</span>
        </span>
        <ChevronRight className="h-4 w-4 shrink-0 text-muted-foreground" aria-hidden="true" />
      </Link>
    </li>
  );
}
