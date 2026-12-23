"use client";

import * as React from "react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, CheckCircle2, Loader2, MessageSquare, MoreVertical, ShieldCheck, Smartphone, StickyNote } from "lucide-react";
import { cn } from "@/lib/utils";
import { addChatExport, ApiError, getPartner, parseError } from "@/lib/api";

const MAX_BYTES = 6 * 1024 * 1024;

/**
 * How to export a WhatsApp chat, after the Stitch "Export Guide"
 * (whatsapp_export_guide), then the file itself. "Got it, I have my file"
 * opens the file picker. When the file's two names don't show which one is
 * you, Diadi asks rather than guess.
 */
export default function ExportGuidePage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const queryClient = useQueryClient();
  const partner = useQuery({ queryKey: ["partner", id], queryFn: () => getPartner(id) });
  const name = partner.data?.name ?? "them";
  const fileInput = React.useRef<HTMLInputElement>(null);
  const [file, setFile] = React.useState<{ name: string; dataBase64: string } | null>(null);
  const [senders, setSenders] = React.useState<string[] | null>(null);
  const [error, setError] = React.useState<string | null>(null);
  const [sending, setSending] = React.useState(false);
  const [added, setAdded] = React.useState<number | null>(null);

  async function send(chosen: { name: string; dataBase64: string }, me?: string) {
    setSending(true);
    setError(null);
    try {
      const result = await addChatExport(id, { ...chosen, me });
      queryClient.setQueryData(["chat-history", id], result.history);
      setSenders(null);
      setAdded(result.added);
    } catch (err) {
      const body = err instanceof ApiError ? (err.detail as { senders?: unknown } | null) : null;
      if (err instanceof ApiError && err.status === 409 && Array.isArray(body?.senders)) {
        setSenders(body.senders.filter((s): s is string => typeof s === "string"));
      } else {
        setError(parseError(err).message);
      }
    } finally {
      setSending(false);
    }
  }

  async function picked(event: React.ChangeEvent<HTMLInputElement>) {
    const chosen = event.target.files?.[0];
    event.target.value = "";
    if (!chosen) return;
    if (chosen.size > MAX_BYTES) {
      setError("That file is too big. Export the chat without media.");
      return;
    }
    const dataBase64 = await toBase64(chosen);
    const next = { name: chosen.name, dataBase64 };
    setFile(next);
    setAdded(null);
    await send(next);
  }

  const steps = [
    {
      icon: Smartphone,
      title: "Open WhatsApp",
      text: "Unlock your phone and open WhatsApp.",
    },
    {
      icon: MessageSquare,
      title: `Open your chat with ${name}`,
      text: `Scroll through your chats and tap the one with ${name}.`,
    },
    {
      icon: MoreVertical,
      title: "Tap “Export chat”",
      text: "Tap their name at the top, scroll to the bottom and choose Export chat. On Android it's under ⋮, More.",
    },
    {
      icon: StickyNote,
      title: "Choose “Without media”",
      text: "A smaller, text-only file. Save it to Files, or send it to yourself, so you can pick it here.",
    },
  ];

  return (
    <div className="page page-narrow flex flex-col">
      <header className="flex items-center justify-between pb-6">
        <Link
          href={`/partners/${id}/history`}
          aria-label="Back to chat history"
          className="flex h-11 w-11 items-center justify-center rounded-full bg-card shadow-sm transition-colors hover:bg-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          <ArrowLeft className="h-5 w-5" aria-hidden="true" />
        </Link>
        <span className="text-xs font-bold uppercase tracking-[0.2em] text-muted-foreground">
          Export guide
        </span>
        <span className="h-11 w-11" aria-hidden="true" />
      </header>

      <h1 className="font-serif text-4xl font-bold leading-tight">
        How to export
        <br />
        your chat
      </h1>
      <p className="mt-3 text-base text-muted-foreground">
        Four steps on your phone, then pick the file here.
      </p>

      <ol className="mt-8 space-y-4">
        {steps.map((step, index) => (
          <li
            key={step.title}
            className="flex gap-4 rounded-[2rem] border border-border/60 bg-card p-5 shadow-[0_8px_30px_rgba(0,0,0,0.04)]"
          >
            <span className="flex h-12 w-12 shrink-0 items-center justify-center rounded-2xl bg-primary/10 text-primary">
              <step.icon className="h-6 w-6" aria-hidden="true" />
            </span>
            <div>
              <p className="text-xs font-bold uppercase tracking-widest text-muted-foreground">
                Step {String(index + 1).padStart(2, "0")}
              </p>
              <p className="mt-1 text-lg font-bold">{step.title}</p>
              <p className="mt-1 text-sm leading-relaxed text-muted-foreground">{step.text}</p>
            </div>
          </li>
        ))}
      </ol>

      <input
        ref={fileInput}
        type="file"
        accept=".txt,.zip,text/plain,application/zip"
        className="sr-only"
        aria-label="Your WhatsApp chat export"
        onChange={picked}
      />

      {senders && file && (
        <fieldset className="mt-8 rounded-[2rem] border border-primary/30 bg-card p-6">
          <legend className="px-2 font-serif text-xl font-bold">Which one is you?</legend>
          <p className="text-sm text-muted-foreground">
            The file has these names in it. Pick yours, so Diadi knows which side is {name}&apos;s.
          </p>
          <div className="mt-4 flex flex-wrap gap-2">
            {senders.map((sender) => (
              <button
                key={sender}
                type="button"
                disabled={sending}
                onClick={() => send(file, sender)}
                className="min-h-11 rounded-full border border-border bg-background px-5 text-base font-semibold transition-colors hover:bg-muted disabled:opacity-60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
              >
                {sender}
              </button>
            ))}
          </div>
        </fieldset>
      )}

      {error && (
        <p role="alert" className="mt-6 text-sm text-destructive">
          {error}
        </p>
      )}

      {added === null && (
        <p className="mt-8 flex gap-3 px-1 text-sm leading-relaxed text-muted-foreground">
          <ShieldCheck className="mt-0.5 h-5 w-5 shrink-0 text-primary" aria-hidden="true" />
          <span>
            Diadi keeps these messages encrypted on its server and analyses them for you. Only you
            see the analysis. {name === "them" ? "They aren't" : `${name} isn't`} told. We suggest
            you tell {name} yourself. Remove {name} and Diadi deletes the messages.
          </span>
        </p>
      )}

      {added !== null ? (
        <div role="status" className="mt-8 rounded-[2rem] bg-primary/10 p-6 text-center">
          <CheckCircle2 className="mx-auto h-8 w-8 text-primary" aria-hidden="true" />
          <p className="mt-2 text-lg font-bold">
            {added === 0
              ? "Nothing new in that file"
              : `${added.toLocaleString()} ${added === 1 ? "message" : "messages"} added`}
          </p>
          <button
            type="button"
            onClick={() => router.push(`/partners/${id}/history`)}
            className="mt-4 min-h-12 w-full rounded-full bg-primary px-6 text-base font-bold text-primary-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2"
          >
            Back to {name}&apos;s history
          </button>
        </div>
      ) : (
        <button
          type="button"
          disabled={sending}
          onClick={() => fileInput.current?.click()}
          className={cn(
            "mt-6 flex min-h-14 w-full items-center justify-center gap-2 rounded-full bg-foreground px-6 py-4 text-lg font-bold text-background shadow-xl transition-transform hover:scale-[1.01] active:scale-[0.99] disabled:opacity-60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2",
          )}
        >
          {sending ? (
            <Loader2 className="h-5 w-5 animate-spin" aria-hidden="true" />
          ) : (
            <CheckCircle2 className="h-5 w-5" aria-hidden="true" />
          )}
          Got it, I have my file
        </button>
      )}
    </div>
  );
}

function toBase64(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      const url = String(reader.result);
      resolve(url.slice(url.indexOf(",") + 1));
    };
    reader.onerror = () => reject(new Error("The file couldn't be read"));
    reader.readAsDataURL(file);
  });
}
