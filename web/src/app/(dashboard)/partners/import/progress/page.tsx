"use client";

import * as React from "react";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { AlertCircle, ArrowLeft, Check, Loader2, Lock, X } from "lucide-react";
import { cn } from "@/lib/utils";
import { getWhatsAppImport } from "@/lib/api";
import type { WhatsAppImportItem } from "@/lib/api/types";

/**
 * Bringing your people in, after the Stitch "Syncing your history" screen
 * (partner_profile_david_14): a ring and one line per person. Each person
 * takes two steps, both started by picking them: the chat is brought in,
 * then Diadi reads it, so what it noticed is there when you open them. The
 * ring counts steps finished; each line says what actually happened
 * (messages kept, how far back WhatsApp gave, where the read stands).
 * There's no "Pause": it carries on if you leave, so the button says that.
 */
export default function ImportProgressPage() {
  const { data } = useQuery({
    queryKey: ["whatsapp-import"],
    queryFn: getWhatsAppImport,
    refetchInterval: (query) => {
      const people = query.state.data?.people ?? [];
      return people.some((p) => !settled(p)) ? 1500 : false;
    },
  });
  const people = data?.people ?? [];
  // Two steps a person: the chat in, then Diadi's read of it.
  const steps = people.length * 2;
  const finished = people.reduce((n, p) => n + (broughtIn(p) ? 1 : 0) + (settled(p) ? 1 : 0), 0);
  const allIn = people.length > 0 && people.every(broughtIn);
  const allDone = people.length > 0 && people.every(settled);
  const percent = steps ? Math.round((finished / steps) * 100) : 0;

  return (
    <div className="page page-narrow flex flex-col items-center">
      <header className="flex w-full items-center justify-between pb-6">
        <Link
          href="/partners/import"
          aria-label="Back to your chats"
          className="flex h-11 w-11 items-center justify-center rounded-full transition-colors hover:bg-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          <ArrowLeft className="h-5 w-5" aria-hidden="true" />
        </Link>
        <span className="text-xs font-bold uppercase tracking-[0.2em] text-muted-foreground">
          Import history
        </span>
        <Link
          href="/partners"
          aria-label="Close"
          className="flex h-11 w-11 items-center justify-center rounded-full transition-colors hover:bg-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          <X className="h-5 w-5" aria-hidden="true" />
        </Link>
      </header>

      <Ring percent={percent} label={allDone ? "Done" : allIn ? "Reading" : "Bringing in"} />

      <h1 className="mt-10 text-center font-serif text-3xl font-bold">
        {allDone ? "Your people are in" : allIn ? "Making sense of your chats" : "Syncing your history"}
      </h1>
      <p className="mt-3 max-w-[320px] text-center text-base leading-relaxed text-muted-foreground">
        {allDone
          ? "WhatsApp gives a newly linked device only part of each chat, so each line says how far back it reached."
          : allIn
            ? "The chats are in. Diadi is reading each one, so what it noticed is there when you open them. You can leave this page; it carries on."
            : "Diadi is bringing in the chats you picked, then reads each one. You can leave this page; it carries on."}
      </p>

      <ul className="mt-10 w-full space-y-5" aria-label="People being brought in">
        {people.map((person) => (
          <Step key={person.partner_id} person={person} />
        ))}
      </ul>

      <Link
        href="/partners"
        className={cn(
          "mt-12 flex min-h-14 w-full items-center justify-center rounded-full px-6 py-4 text-lg font-bold transition-transform hover:scale-[1.01] active:scale-[0.99] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2",
          allDone ? "bg-primary text-primary-foreground shadow-lg" : "bg-muted text-foreground",
        )}
      >
        {allDone ? "See your people" : "Keep going in the background"}
      </Link>
      <p className="mt-6 flex items-center gap-2 text-sm text-muted-foreground">
        <Lock className="h-4 w-4" aria-hidden="true" />
        Encrypted on Diadi&apos;s server. Only you see it.
      </p>
    </div>
  );
}

function Ring({ percent, label }: { percent: number; label: string }) {
  const radius = 120;
  const circumference = 2 * Math.PI * radius;
  return (
    <div
      role="progressbar"
      aria-label="People brought in"
      aria-valuenow={percent}
      aria-valuemin={0}
      aria-valuemax={100}
      className="relative flex h-64 w-64 items-center justify-center rounded-full shadow-[0_0_60px_rgba(84,125,101,0.12)]"
    >
      <svg viewBox="0 0 260 260" className="absolute inset-0 -rotate-90" aria-hidden="true">
        <circle cx="130" cy="130" r={radius} fill="none" strokeWidth="10" className="stroke-muted" />
        <circle
          cx="130"
          cy="130"
          r={radius}
          fill="none"
          strokeWidth="10"
          strokeLinecap="round"
          strokeDasharray={circumference}
          strokeDashoffset={circumference * (1 - percent / 100)}
          className="stroke-primary transition-[stroke-dashoffset] duration-700"
        />
      </svg>
      <div className="text-center">
        <p className="font-serif text-6xl font-bold">{percent}%</p>
        <p className="mt-1 text-sm font-semibold uppercase tracking-widest text-muted-foreground">
          {label}
        </p>
      </div>
    </div>
  );
}

/** The chat itself has been brought in (or couldn't be). */
function broughtIn(person: WhatsAppImportItem): boolean {
  return person.status === "done" || person.status === "failed";
}

/** Nothing more will happen for this person by itself. */
function settled(person: WhatsAppImportItem): boolean {
  if (!broughtIn(person)) return false;
  return person.status === "failed" || (person.read !== "reading" && person.read !== null);
}

function Step({ person }: { person: WhatsAppImportItem }) {
  const done = settled(person) && person.status === "done";
  const failed = person.status === "failed";
  return (
    <li className="flex items-start gap-4" data-testid="import-step">
      <span
        className={cn(
          "mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-full",
          done && "bg-primary/15 text-primary",
          failed && "bg-destructive/10 text-destructive",
        )}
      >
        {done ? (
          <Check className="h-4 w-4" aria-hidden="true" />
        ) : failed ? (
          <AlertCircle className="h-4 w-4" aria-hidden="true" />
        ) : (
          <Loader2 className="h-5 w-5 animate-spin text-primary" aria-hidden="true" />
        )}
      </span>
      <div>
        <p className="text-lg font-semibold">{person.name}</p>
        <p className="text-sm text-muted-foreground">{stepLine(person)}</p>
        {person.status === "done" && readLine(person) && (
          <p className="text-sm text-muted-foreground" data-testid="import-read">
            {readLine(person)}
          </p>
        )}
      </div>
    </li>
  );
}

/** Where Diadi's read of the chat stands, once the chat is in. */
function readLine(person: WhatsAppImportItem): string | null {
  switch (person.read) {
    case "reading":
      return "Diadi is reading the chat…";
    case "ready":
      // Under 12 messages there's nothing Diadi says it noticed.
      return person.messages < 12
        ? "Read. It's early to say much yet."
        : "Read. What Diadi noticed is on their page.";
    case "failed":
      return "Diadi couldn't read the chat just now. It tries again when you open their page.";
    case "too_few":
      return person.messages === 0 ? null : "Too few messages to say anything yet.";
    default:
      // Reading is switched off on this Diadi: nothing to say.
      return null;
  }
}

function stepLine(person: WhatsAppImportItem): string {
  if (person.status === "failed") return "Couldn't bring in this chat. Try again later.";
  if (person.status === "queued") return "Waiting its turn…";
  if (person.status !== "done") return "Bringing in messages…";
  if (person.messages === 0) return "No messages came through from WhatsApp.";
  const count = `${person.messages.toLocaleString()} ${person.messages === 1 ? "message" : "messages"}`;
  if (!person.oldest_at) return count;
  const since = new Date(person.oldest_at).toLocaleDateString(undefined, {
    day: "numeric",
    month: "long",
    year: "numeric",
  });
  return `${count}, back to ${since}`;
}
