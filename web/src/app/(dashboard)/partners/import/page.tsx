"use client";

import * as React from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Check, Loader2, Lock, MessageCircle, Search, ShieldCheck } from "lucide-react";
import { cn } from "@/lib/utils";
import { importWhatsAppChats, listWhatsAppChats, parseError } from "@/lib/api";
import type { WhatsAppChatChoice } from "@/lib/api/types";

/**
 * Pick who to bring in from WhatsApp (docs/diadi-first-run.md, step 3), after
 * the Stitch "Select WhatsApp History" screen (partner_profile_david_17).
 * Nothing is ticked to start with, groups never show, and the design's lines
 * that aren't true of Diadi ("Visible to AI only", Shared/Private per chat)
 * say what happens instead.
 */
export default function ImportPeoplePage() {
  const router = useRouter();
  const queryClient = useQueryClient();
  const { data, error, isLoading } = useQuery({
    queryKey: ["whatsapp-chats"],
    queryFn: listWhatsAppChats,
    retry: false,
  });
  const [picked, setPicked] = React.useState<string[]>([]);
  const [search, setSearch] = React.useState("");
  const bring = useMutation({
    mutationFn: () => importWhatsAppChats(picked),
    onSuccess: (status) => {
      queryClient.setQueryData(["whatsapp-import"], status);
      queryClient.invalidateQueries({ queryKey: ["partners"] });
      router.push("/partners/import/progress");
    },
  });

  const max = data?.max_people ?? 10;
  const full = picked.length >= max;
  const shown = (data?.chats ?? []).filter((c) =>
    c.name.toLowerCase().includes(search.trim().toLowerCase()),
  );
  const toggle = (chatId: string) =>
    setPicked((now) =>
      now.includes(chatId) ? now.filter((id) => id !== chatId) : full ? now : [...now, chatId],
    );

  return (
    <div className="mx-auto flex max-w-md flex-col pb-32">
      <header className="flex items-center justify-between pb-4">
        <Link
          href="/hub"
          aria-label="Back"
          className="flex h-11 w-11 items-center justify-center rounded-full bg-card shadow-sm transition-colors hover:bg-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          <ArrowLeft className="h-5 w-5" aria-hidden="true" />
        </Link>
        <span className="text-xs font-bold uppercase tracking-[0.2em] text-muted-foreground">
          Import sync
        </span>
        <span className="h-11 w-11" aria-hidden="true" />
      </header>

      <div className="flex flex-col items-center text-center">
        <span className="mb-5 inline-flex items-center gap-1.5 rounded-full border border-primary/20 bg-primary/10 px-4 py-1.5 text-xs font-bold uppercase tracking-wider text-primary">
          <Lock className="h-3.5 w-3.5" aria-hidden="true" />
          Only you see this
        </span>
        <h1 className="font-serif text-3xl font-bold leading-tight md:text-4xl">
          Select WhatsApp History
        </h1>
        <p className="mt-3 max-w-[340px] text-base leading-relaxed text-muted-foreground">
          Pick up to {max} people. Diadi brings in both sides of each chat you pick, and nothing
          from the rest.
        </p>
      </div>

      {isLoading && (
        <p role="status" className="mt-10 flex items-center justify-center gap-2 text-muted-foreground">
          <Loader2 className="h-5 w-5 animate-spin" aria-hidden="true" />
          Reading your chat list…
        </p>
      )}
      {error && <NotReady message={parseError(error).message} status={parseError(error).status} />}

      {data && (
        <>
          <div className="mt-8 flex items-center gap-4 rounded-[2rem] border border-border/60 bg-card p-5 shadow-[0_8px_30px_rgba(0,0,0,0.06)]">
            <span className="flex h-12 w-12 shrink-0 items-center justify-center rounded-full bg-[#25D366]/15 text-[#128C4A]">
              <MessageCircle className="h-6 w-6" aria-hidden="true" />
            </span>
            <div className="min-w-0 flex-1">
              <p className="text-xs font-bold uppercase tracking-widest text-muted-foreground">
                Connected account
              </p>
              <p className="text-lg font-bold">
                {data.phone_ending ? `Number ending ${data.phone_ending}` : "WhatsApp"}
              </p>
            </div>
            <Link
              href="/account#whatsapp"
              className="text-sm font-bold uppercase tracking-wider text-primary hover:underline"
            >
              Change
            </Link>
          </div>

          <label className="relative mt-6 block">
            <span className="sr-only">Search conversations</span>
            <Search
              className="pointer-events-none absolute left-5 top-1/2 h-5 w-5 -translate-y-1/2 text-muted-foreground"
              aria-hidden="true"
            />
            <input
              type="search"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search conversations…"
              className="h-14 w-full rounded-full border border-border/60 bg-card pl-14 pr-5 text-base shadow-sm placeholder:text-muted-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
            />
          </label>

          <div className="mt-8 flex items-baseline justify-between px-1">
            <h2 className="font-serif text-2xl font-bold">Recent Conversations</h2>
            <span className="text-sm text-muted-foreground" aria-live="polite">
              {picked.length} of {max} picked
            </span>
          </div>

          {data.chats.length === 0 ? (
            <p className="mt-4 rounded-[2rem] border border-dashed border-border p-6 text-center text-sm text-muted-foreground">
              No one-to-one chats on this phone yet.
            </p>
          ) : (
            <ul className="mt-4 space-y-3" aria-label="Your chats">
              {shown.map((chat) => (
                <ChatRow
                  key={chat.chat_id}
                  chat={chat}
                  picked={picked.includes(chat.chat_id)}
                  disabled={full && !picked.includes(chat.chat_id)}
                  onToggle={() => toggle(chat.chat_id)}
                />
              ))}
            </ul>
          )}

          <p className="mt-8 flex gap-3 px-1 text-sm leading-relaxed text-muted-foreground">
            <ShieldCheck className="mt-0.5 h-5 w-5 shrink-0 text-primary" aria-hidden="true" />
            Diadi keeps the messages of the people you bring in, encrypted on its server, and
            analyses them for you. Only you see the analysis. Nobody is told, and nothing is sent to
            them. Remove someone and Diadi deletes their messages.
          </p>

          {bring.error && (
            <p role="alert" className="mt-4 text-sm text-destructive">
              {parseError(bring.error).message}
            </p>
          )}

          <div className="fixed inset-x-0 bottom-20 z-20 px-4 md:bottom-6">
            <button
              type="button"
              disabled={picked.length === 0 || bring.isPending}
              onClick={() => bring.mutate()}
              className="mx-auto flex min-h-14 w-full max-w-md items-center justify-center gap-2 rounded-full bg-foreground px-6 py-4 text-lg font-bold text-background shadow-xl transition-transform hover:scale-[1.01] active:scale-[0.99] disabled:cursor-not-allowed disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2"
            >
              {bring.isPending ? (
                <Loader2 className="h-5 w-5 animate-spin" aria-hidden="true" />
              ) : (
                <Check className="h-5 w-5" aria-hidden="true" />
              )}
              {picked.length === 0
                ? "Pick who to bring in"
                : `Bring in ${picked.length} ${picked.length === 1 ? "person" : "people"}`}
            </button>
          </div>
        </>
      )}
    </div>
  );
}

function ChatRow({
  chat,
  picked,
  disabled,
  onToggle,
}: {
  chat: WhatsAppChatChoice;
  picked: boolean;
  disabled: boolean;
  onToggle: () => void;
}) {
  const id = `chat-${chat.chat_id.replace(/[^A-Za-z0-9]/g, "")}`;
  return (
    <li
      className={cn(
        "flex items-center gap-4 rounded-[2rem] border p-5 transition-colors",
        picked ? "border-primary/30 bg-card shadow-[0_8px_30px_rgba(0,0,0,0.06)]" : "border-border/40 bg-card/60",
      )}
    >
      <div className="min-w-0 flex-1">
        <label htmlFor={id} className="block truncate text-lg font-semibold">
          {chat.name}
        </label>
        <p className="text-sm text-muted-foreground">
          {chat.partner_id ? "Already in Diadi · " : ""}
          {chat.last_at ? `Last message ${lastActive(chat.last_at)}` : "No recent messages"}
        </p>
      </div>
      <input
        id={id}
        type="checkbox"
        role="switch"
        aria-checked={picked}
        checked={picked}
        disabled={disabled}
        onChange={onToggle}
        className="peer sr-only"
      />
      <span
        aria-hidden="true"
        onClick={disabled ? undefined : onToggle}
        className={cn(
          "relative flex h-8 w-14 shrink-0 cursor-pointer items-center rounded-full px-1 transition-colors peer-focus-visible:ring-2 peer-focus-visible:ring-ring peer-focus-visible:ring-offset-2",
          picked ? "bg-primary" : "bg-input",
          disabled && "cursor-not-allowed opacity-50",
        )}
      >
        <span
          className={cn(
            "flex h-6 w-6 items-center justify-center rounded-full bg-background shadow transition-transform",
            picked && "translate-x-6",
          )}
        >
          {picked && <Check className="h-3.5 w-3.5 text-primary" aria-hidden="true" />}
        </span>
      </span>
    </li>
  );
}

function NotReady({ message, status }: { message: string; status?: number }) {
  const needsLink = status === 409 || status === 403;
  return (
    <div className="mt-10 rounded-[2rem] border border-border/60 bg-card p-6 text-center">
      <p className="text-base">{needsLink ? "Link your WhatsApp first." : message}</p>
      {needsLink && (
        <Link
          href="/account#whatsapp"
          className="mt-4 inline-flex min-h-11 items-center rounded-full bg-primary px-6 font-bold text-primary-foreground"
        >
          Link WhatsApp
        </Link>
      )}
    </div>
  );
}

function lastActive(iso: string): string {
  const then = new Date(iso);
  const days = Math.floor((Date.now() - then.getTime()) / 86_400_000);
  if (days <= 0) return "today";
  if (days === 1) return "yesterday";
  if (days < 7) return `${days} days ago`;
  return then.toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
}
