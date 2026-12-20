"use client";

import * as React from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { Heart, Scale, Target, X } from "lucide-react";
import { cn } from "@/lib/utils";
import { PartnerAvatar } from "@/components/partners";
import { createTalk, getAccount, listPartners, parseError } from "@/lib/api";
import type { FacilitatorPersona, Platform } from "@/types/talk";

/**
 * Schedule a talk, after the Stitch "Schedule New Event" screen
 * (diadi_home_hub_8). It makes a real talk with a time: topic (its goal), who
 * it's with, when, the facilitator's role and the meeting link. Someone new
 * goes through the full setup, which asks for more. No calendar is touched.
 */

const ROLES: { persona: FacilitatorPersona; label: string; line: string; Icon: React.ElementType }[] = [
  { persona: "neutral_mediator", label: "Neutral", line: "Even-handed", Icon: Scale },
  { persona: "deep_empath", label: "Empathetic", line: "Focus on feelings", Icon: Heart },
  { persona: "decision_catalyst", label: "Decisive", line: "Toward a decision", Icon: Target },
];

function platformOf(url: string): Platform | null {
  try {
    const parsed = new URL(url);
    if (parsed.protocol !== "https:") return null;
    const host = parsed.hostname.toLowerCase();
    // The host itself or a subdomain of it: "evilzoom.us" isn't Zoom.
    const on = (domain: string) => host === domain || host.endsWith(`.${domain}`);
    if (on("meet.google.com")) return "meet";
    if (on("zoom.us")) return "zoom";
    if (on("teams.microsoft.com") || on("teams.live.com")) return "teams";
  } catch {
    return null;
  }
  return null;
}

function localDate(d: Date): string {
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

const field =
  "min-h-14 w-full rounded-full border border-border bg-card px-6 text-base shadow-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring";
const label = "mb-2 block text-xs font-bold uppercase tracking-widest text-muted-foreground";

export default function ScheduleTalkPage() {
  const router = useRouter();
  const partners = useQuery({ queryKey: ["partners"], queryFn: listPartners });
  const account = useQuery({ queryKey: ["account"], queryFn: getAccount, retry: false });
  const [topic, setTopic] = React.useState("");
  const [who, setWho] = React.useState<string | null>(null);
  const [date, setDate] = React.useState(() => localDate(new Date()));
  const [time, setTime] = React.useState("10:00");
  const [persona, setPersona] = React.useState<FacilitatorPersona>("neutral_mediator");
  const [link, setLink] = React.useState("");
  const [error, setError] = React.useState<string | null>(null);
  const [saving, setSaving] = React.useState(false);

  const people = partners.data?.partners ?? [];
  const partner = people.find((p) => p.id === who);

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setError(null);
    if (!topic.trim()) return setError("Add a topic.");
    if (!partner) return setError("Pick who it's with.");
    const at = new Date(`${date}T${time}`);
    if (Number.isNaN(at.getTime())) return setError("Pick a date and time.");
    if (at.getTime() < Date.now()) return setError("Pick a time that hasn't passed.");
    const platform = platformOf(link.trim());
    if (!platform) return setError("Add a Google Meet, Zoom or Teams link for the call.");
    setSaving(true);
    try {
      const made = await createTalk({
        goal: topic.trim(),
        relationship_context: partner.relationship_context ?? "",
        partner_name: partner.name,
        partner_id: partner.id,
        creator_name: account.data?.name?.trim() || undefined,
        facilitator: {
          persona,
          interrupt_authority: true,
          direct_inquiry: true,
          silence_detection: true,
        },
        duration_minutes: 30,
        scheduled_at: at.toISOString(),
        platform,
        meeting_url: link.trim(),
      });
      router.push(`/talks/${made.id || made.talk_id}`);
    } catch (err) {
      setError(parseError(err).message);
      setSaving(false);
    }
  }

  return (
    <div className="page page-narrow flex flex-col gap-8">
      <Link
        href="/coming-up"
        aria-label="Close"
        className="flex h-12 w-12 items-center justify-center rounded-full bg-card shadow-sm hover:bg-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
      >
        <X className="h-5 w-5" aria-hidden="true" />
      </Link>
      <h1 className="font-serif text-4xl font-bold leading-tight">Schedule a call</h1>

      <form onSubmit={submit} className="flex flex-col gap-6" noValidate>
        <div>
          <label htmlFor="topic" className={label}>
            Topic
          </label>
          <input
            id="topic"
            value={topic}
            maxLength={200}
            onChange={(e) => setTopic(e.target.value)}
            placeholder="e.g. Plan the school holidays"
            className={field}
          />
        </div>

        <fieldset>
          <legend className={label}>With who</legend>
          {people.length === 0 ? (
            <p className="text-sm text-muted-foreground">
              No one yet.{" "}
              <Link href="/talks/new" className="font-semibold text-foreground underline underline-offset-4">
                Set up a call with someone new
              </Link>
              .
            </p>
          ) : (
            <div className="flex flex-wrap gap-2">
              {people.map((p) => (
                <button
                  key={p.id}
                  type="button"
                  aria-pressed={who === p.id}
                  onClick={() => setWho(p.id)}
                  className={cn(
                    "inline-flex min-h-11 items-center gap-2 rounded-full pl-2 pr-5 text-sm font-semibold transition-colors",
                    who === p.id ? "bg-primary text-primary-foreground" : "bg-primary/10 text-secondary hover:bg-primary/20",
                  )}
                >
                  <PartnerAvatar
                    partnerId={p.id}
                    name={p.name}
                    hasPhoto={p.has_photo}
                    className="h-7 w-7 bg-card text-sm"
                  />
                  {p.name}
                </button>
              ))}
              <Link
                href="/talks/new"
                className="flex min-h-11 items-center rounded-full border border-dashed border-border px-5 text-sm font-semibold text-muted-foreground hover:bg-muted"
              >
                Someone new
              </Link>
            </div>
          )}
        </fieldset>

        <div className="grid grid-cols-2 gap-3">
          <div>
            <label htmlFor="date" className={label}>
              Date
            </label>
            <input id="date" type="date" value={date} onChange={(e) => setDate(e.target.value)} className={field} />
          </div>
          <div>
            <label htmlFor="time" className={label}>
              Time
            </label>
            <input id="time" type="time" value={time} onChange={(e) => setTime(e.target.value)} className={field} />
          </div>
        </div>

        <fieldset>
          <legend className={label}>Facilitator&apos;s role</legend>
          <div className="grid grid-cols-3 gap-2">
            {ROLES.map(({ persona: p, label: name, line, Icon }) => (
              <button
                key={p}
                type="button"
                aria-pressed={persona === p}
                onClick={() => setPersona(p)}
                className={cn(
                  "flex flex-col items-center gap-2 rounded-[1.5rem] border-2 bg-card p-4 text-center transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
                  persona === p ? "border-primary bg-primary/5" : "border-transparent shadow-sm hover:bg-muted",
                )}
              >
                <span className="flex h-11 w-11 items-center justify-center rounded-full bg-muted">
                  <Icon className="h-5 w-5 text-primary" aria-hidden="true" />
                </span>
                <span className="font-semibold">{name}</span>
                <span className="text-xs text-muted-foreground">{line}</span>
              </button>
            ))}
          </div>
        </fieldset>

        <div>
          <label htmlFor="meeting-link" className={label}>
            Meeting link
          </label>
          <input
            id="meeting-link"
            type="url"
            value={link}
            onChange={(e) => setLink(e.target.value)}
            placeholder="https://meet.google.com/…"
            className={field}
          />
          <p className="mt-2 px-2 text-xs text-muted-foreground">Diadi joins when you start the call.</p>
        </div>

        {error && (
          <p role="alert" className="text-sm text-destructive">
            {error}
          </p>
        )}

        <button
          type="submit"
          disabled={saving}
          className="min-h-14 rounded-full bg-primary text-lg font-bold text-primary-foreground shadow-md transition-colors hover:bg-secondary disabled:opacity-60"
        >
          {saving ? "Scheduling…" : "Schedule call"}
        </button>
        {partner && (
          <p className="-mt-3 text-center text-xs text-muted-foreground">
            Then share the invite with {partner.name} from the call&apos;s page.
          </p>
        )}
      </form>
    </div>
  );
}
