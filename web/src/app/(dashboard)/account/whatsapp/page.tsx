"use client";

import * as React from "react";
import Link from "next/link";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowLeft,
  Check,
  FileText,
  Filter,
  Loader2,
  MessageCircle,
  Plus,
  RefreshCw,
  ShieldCheck,
  Trash2,
  X,
} from "lucide-react";
import { cn } from "@/lib/utils";
import {
  forgetChatHistory,
  getManageSync,
  parseError,
  saveWordsLeftOut,
  syncChatHistory,
} from "@/lib/api";
import type { ManagedPerson, ManageSync } from "@/lib/api/types";

/**
 * Manage sync, after Stitch partner_profile_david_5: the linked phone (shown
 * only to who may link it), words whose messages aren't kept, and everyone
 * whose chat Diadi keeps, to sync
 * again or forget. Left out because nothing real stands behind them: "Write
 * access / AI suggests replies", automatic Financial/Medical categories,
 * sender exclusions (one-to-one chats only), and Shared/Private per contact
 * (it's all private to you). "End-to-End Encrypted" becomes what's true.
 */
export default function ManageSyncPage() {
  const { data, error } = useQuery({
    queryKey: ["whatsapp-manage"],
    queryFn: getManageSync,
    retry: false,
    refetchInterval: (query) =>
      query.state.data?.people.some((p) => p.status === "queued" || p.status === "reading")
        ? 1500
        : false,
  });

  return (
    <div className="page page-narrow flex flex-col">
      <header className="flex items-center justify-between pb-6">
        <Link
          href="/account#whatsapp"
          aria-label="Back to Settings"
          className="flex h-11 w-11 items-center justify-center rounded-full bg-card shadow-sm transition-colors hover:bg-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          <ArrowLeft className="h-5 w-5" aria-hidden="true" />
        </Link>
        <h1 className="text-xs font-bold uppercase tracking-[0.2em] text-muted-foreground">
          Manage sync
        </h1>
        <span className="h-11 w-11" aria-hidden="true" />
      </header>

      {error && (
        <p role="alert" className="text-sm text-destructive">
          {parseError(error).status === 401
            ? "Sign in to manage what Diadi keeps."
            : parseError(error).message}
        </p>
      )}
      {data && <Manage data={data} />}
    </div>
  );
}

function Manage({ data }: { data: ManageSync }) {
  return (
    <>
      <section
        aria-label={data.can_link ? "Linked phone" : "How chats are kept"}
        className="flex flex-col items-center rounded-[2rem] border border-border/60 bg-card p-6 text-center shadow-[0_8px_30px_rgba(0,0,0,0.06)]"
      >
        {data.can_link && (
          <>
            <span className="relative flex h-16 w-16 items-center justify-center rounded-3xl bg-[#25D366] text-white">
              <MessageCircle className="h-8 w-8" aria-hidden="true" />
              {data.linked && (
                <span className="absolute -bottom-1.5 -right-1.5 flex h-7 w-7 items-center justify-center rounded-full border-4 border-card bg-status-active text-white">
                  <Check className="h-3.5 w-3.5" aria-hidden="true" />
                </span>
              )}
            </span>
            <p className="mt-4 font-serif text-2xl font-bold">
              {data.phone_ending
                ? `Number ending ${data.phone_ending}`
                : data.linked
                  ? "WhatsApp linked"
                  : "WhatsApp not linked"}
            </p>
          </>
        )}
        <p
          className={cn(
            "flex items-center gap-1.5 text-sm text-muted-foreground",
            data.can_link && "mt-2",
          )}
        >
          <ShieldCheck className="h-4 w-4 text-primary" aria-hidden="true" />
          Kept encrypted on Diadi&apos;s server, for you alone
        </p>
        {data.live && data.people.length > 0 && (
          <p className="mt-2 flex items-center gap-1.5 text-sm text-muted-foreground" data-testid="sync-live">
            <span aria-hidden="true" className="h-2 w-2 rounded-full bg-status-active" />
            Live: these chats stay current by themselves
          </p>
        )}
        {!data.enabled && (
          <p className="mt-3 text-sm text-muted-foreground">
            Bringing chats in is switched off on this Diadi.
          </p>
        )}
      </section>

      <WordsLeftOutCard words={data.words} max={data.max_words} enabled={data.enabled} />
      <People data={data} />
    </>
  );
}

function WordsLeftOutCard({ words, max, enabled }: { words: string[]; max: number; enabled: boolean }) {
  const queryClient = useQueryClient();
  const [draft, setDraft] = React.useState("");
  const [pending, setPending] = React.useState<string[] | null>(null);
  const [removed, setRemoved] = React.useState<number | null>(null);
  const save = useMutation({
    mutationFn: saveWordsLeftOut,
    onSuccess: (saved) => {
      setPending(null);
      setDraft("");
      setRemoved(saved.removed);
      queryClient.invalidateQueries({ queryKey: ["whatsapp-manage"] });
    },
  });
  const adding = draft.trim().toLowerCase();

  return (
    <section aria-labelledby="words-heading" className="mt-8">
      <h2
        id="words-heading"
        className="flex items-center gap-2 px-1 text-xs font-bold uppercase tracking-widest text-muted-foreground"
      >
        <Filter className="h-4 w-4" aria-hidden="true" />
        Words to leave out
      </h2>
      <div className="mt-3 rounded-[2rem] border border-border/60 bg-card p-5">
        <p className="text-sm leading-relaxed text-muted-foreground">
          Messages with any of these words aren&apos;t kept. A word also leaves out longer words
          that start with it (&ldquo;loan&rdquo; leaves out &ldquo;loans&rdquo;). Ones kept
          already are deleted, and that can&apos;t be undone.
        </p>
        {words.length > 0 && (
          <ul className="mt-4 flex flex-wrap gap-2" aria-label="Words left out">
            {words.map((word) => (
              <li
                key={word}
                className="flex items-center gap-1 rounded-full bg-muted py-1 pl-4 pr-1 text-sm font-semibold"
              >
                {word}
                <button
                  type="button"
                  aria-label={`Stop leaving out ${word}`}
                  disabled={save.isPending}
                  onClick={() => save.mutate(words.filter((w) => w !== word))}
                  className="relative flex h-8 w-8 items-center justify-center rounded-full after:absolute after:-inset-1.5 after:content-[''] hover:bg-background focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                >
                  <X className="h-4 w-4" aria-hidden="true" />
                </button>
              </li>
            ))}
          </ul>
        )}
        {pending ? (
          <div role="group" aria-label="Confirm" className="mt-4 rounded-2xl bg-destructive/5 p-4">
            <p className="text-sm">
              Leave out &ldquo;{pending[pending.length - 1]}&rdquo;? Kept messages with it are
              deleted for good.
            </p>
            <div className="mt-3 flex gap-2">
              <button
                type="button"
                onClick={() => save.mutate(pending)}
                disabled={save.isPending}
                className="flex min-h-11 items-center gap-2 rounded-full bg-destructive px-5 text-sm font-bold text-destructive-foreground"
              >
                {save.isPending && <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />}
                Leave it out
              </button>
              <button
                type="button"
                onClick={() => setPending(null)}
                className="min-h-11 rounded-full px-5 text-sm font-bold hover:bg-muted"
              >
                Cancel
              </button>
            </div>
          </div>
        ) : (
          <form
            className="mt-4 flex gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              if (adding.length < 2 || words.includes(adding)) return;
              setRemoved(null);
              setPending([...words, adding]);
            }}
          >
            <label className="sr-only" htmlFor="word-to-leave-out">
              A word to leave out
            </label>
            <input
              id="word-to-leave-out"
              value={draft}
              maxLength={40}
              disabled={!enabled || words.length >= max}
              onChange={(e) => setDraft(e.target.value)}
              placeholder={words.length >= max ? `Up to ${max} words` : "Add a word"}
              className="h-11 min-w-0 flex-1 rounded-full border border-border bg-background px-4 text-base focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
            />
            <button
              type="submit"
              aria-label="Add word"
              disabled={adding.length < 2 || !enabled}
              className="flex h-11 w-11 items-center justify-center rounded-full bg-primary text-primary-foreground disabled:opacity-50"
            >
              <Plus className="h-5 w-5" aria-hidden="true" />
            </button>
          </form>
        )}
        {removed !== null && (
          <p role="status" className="mt-3 text-sm text-muted-foreground">
            {removed === 0
              ? "Saved. No kept messages had those words."
              : `Saved. ${removed} kept ${removed === 1 ? "message was" : "messages were"} deleted.`}
          </p>
        )}
        {save.error && (
          <p role="alert" className="mt-3 text-sm text-destructive">
            {parseError(save.error).message}
          </p>
        )}
      </div>
    </section>
  );
}

function People({ data }: { data: ManageSync }) {
  const queryClient = useQueryClient();
  const [selected, setSelected] = React.useState<string[]>([]);
  const [confirming, setConfirming] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);
  const [busy, setBusy] = React.useState(false);
  const chosen = data.people.filter((p) => selected.includes(p.partner_id));
  const syncable = chosen.filter((p) => p.from_phone);

  async function run(each: (p: ManagedPerson) => Promise<unknown>, people: ManagedPerson[]) {
    setBusy(true);
    setError(null);
    try {
      for (const person of people) await each(person);
      setSelected([]);
    } catch (err) {
      setError(parseError(err).message);
    } finally {
      setBusy(false);
      setConfirming(false);
      await queryClient.invalidateQueries({ queryKey: ["whatsapp-manage"] });
    }
  }

  return (
    <section aria-labelledby="people-heading" className="mt-8">
      <div className="flex items-baseline justify-between px-1">
        <h2
          id="people-heading"
          className="text-xs font-bold uppercase tracking-widest text-muted-foreground"
        >
          Data management
        </h2>
        {data.people.length > 0 && (
          <button
            type="button"
            onClick={() =>
              setSelected(
                selected.length === data.people.length ? [] : data.people.map((p) => p.partner_id),
              )
            }
            className="min-h-11 text-sm font-bold text-secondary"
          >
            {selected.length === data.people.length ? "Select none" : "Select all"}
          </button>
        )}
      </div>

      <div className="mt-3 grid grid-cols-2 gap-3">
        {data.can_sync && (
          <Link
            href="/partners/import"
            className="flex min-h-14 items-center gap-2 rounded-2xl border border-border/60 bg-card px-4 text-sm font-bold transition-colors hover:bg-muted/40"
          >
            <Plus className="h-5 w-5 text-primary" aria-hidden="true" />
            Bring in people
          </Link>
        )}
        <Link
          href="/partners"
          className="flex min-h-14 items-center gap-2 rounded-2xl border border-border/60 bg-card px-4 text-sm font-bold transition-colors hover:bg-muted/40"
        >
          <FileText className="h-5 w-5 text-primary" aria-hidden="true" />
          Upload an export
        </Link>
      </div>

      {data.people.length === 0 ? (
        <p className="mt-4 rounded-[2rem] border border-dashed border-border p-6 text-center text-sm text-muted-foreground">
          Diadi keeps no chats for you yet.
        </p>
      ) : (
        <ul className="mt-4 space-y-3" aria-label="Chats Diadi keeps">
          {data.people.map((person) => {
            const on = selected.includes(person.partner_id);
            return (
              <li
                key={person.partner_id}
                className={cn(
                  "flex items-center gap-4 rounded-[2rem] border bg-card p-4 transition-colors",
                  on ? "border-primary/40" : "border-border/40",
                )}
              >
                <input
                  type="checkbox"
                  id={`pick-${person.partner_id}`}
                  checked={on}
                  onChange={() =>
                    setSelected((now) =>
                      on ? now.filter((id) => id !== person.partner_id) : [...now, person.partner_id],
                    )
                  }
                  className="h-6 w-6 shrink-0 accent-[hsl(var(--primary))]"
                />
                <label htmlFor={`pick-${person.partner_id}`} className="min-w-0 flex-1">
                  <span className="block truncate text-lg font-semibold">{person.name}</span>
                  <span className="block text-sm text-muted-foreground">{personLine(person)}</span>
                </label>
                <Link
                  href={`/partners/${person.partner_id}/history`}
                  className="-mr-2 inline-flex min-h-11 shrink-0 items-center rounded-full px-2 text-sm font-bold text-secondary hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                  aria-label={`${person.name}'s chat history`}
                >
                  History
                </Link>
              </li>
            );
          })}
        </ul>
      )}

      {error && (
        <p role="alert" className="mt-4 text-sm text-destructive">
          {error}
        </p>
      )}

      {chosen.length > 0 && (
        <div className="sticky bottom-[calc(5.5rem+env(safe-area-inset-bottom))] z-20 mt-8 md:bottom-6">
          <div
            role="group"
            aria-label="With the selected people"
            className="flex items-center gap-2 rounded-full bg-foreground p-2 pl-6 text-background shadow-xl"
          >
            <span className="flex-1 text-sm font-bold">{chosen.length} selected</span>
            {confirming ? (
              <>
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => run((p) => forgetChatHistory(p.partner_id), chosen)}
                  className="flex min-h-11 items-center gap-2 rounded-full bg-destructive px-4 text-sm font-bold text-destructive-foreground"
                >
                  {busy && <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />}
                  Delete for good
                </button>
                <button
                  type="button"
                  onClick={() => setConfirming(false)}
                  className="min-h-11 rounded-full px-3 text-sm font-bold"
                >
                  Cancel
                </button>
              </>
            ) : (
              <>
                {data.can_sync && syncable.length > 0 && (
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => run((p) => syncChatHistory(p.partner_id), syncable)}
                    className="flex min-h-11 items-center gap-2 rounded-full bg-background/15 px-4 text-sm font-bold"
                  >
                    <RefreshCw className="h-4 w-4" aria-hidden="true" />
                    Sync again
                  </button>
                )}
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => setConfirming(true)}
                  className="flex min-h-11 items-center gap-2 rounded-full bg-background/15 px-4 text-sm font-bold"
                >
                  <Trash2 className="h-4 w-4" aria-hidden="true" />
                  Delete messages
                </button>
              </>
            )}
          </div>
        </div>
      )}
    </section>
  );
}

function personLine(person: ManagedPerson): string {
  if (person.status === "queued" || person.status === "reading") return "Syncing now…";
  if (person.status === "failed") return "The last sync couldn't read this chat";
  const count = `${person.messages.toLocaleString()} ${person.messages === 1 ? "message" : "messages"}`;
  const source = person.from_phone ? "from your phone" : "from an export";
  return `${count}, ${source}`;
}
