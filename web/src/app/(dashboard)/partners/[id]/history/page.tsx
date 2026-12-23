"use client";

import * as React from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, FileText, Loader2, MessageCircle, RefreshCw, ShieldCheck } from "lucide-react";
import { getChatHistory, getChatShared, getPartner, parseError, syncChatHistory } from "@/lib/api";
import type { ChatHistory, ChatShared, SharedCounts } from "@/lib/api/types";
import { filesOf, MEDIA, plural } from "@/components/activity/days";
import { exportAge } from "@/components/partners/export-age";

/**
 * One person's chat history, after the Stitch "Sync history with David"
 * screen (onboarding_link_partner_history). WhatsApp only: the design's Gmail
 * and Calendar rows and its "Context strength" score aren't built (nothing
 * real stands behind them), and its "end-to-end… only patterns" line isn't
 * true of Diadi, so the plan's wording replaces it.
 */
export default function PartnerHistoryPage() {
  const { id } = useParams<{ id: string }>();
  const queryClient = useQueryClient();
  const partner = useQuery({ queryKey: ["partner", id], queryFn: () => getPartner(id) });
  const history = useQuery({
    queryKey: ["chat-history", id],
    queryFn: () => getChatHistory(id),
    refetchInterval: (query) => {
      const status = query.state.data?.status;
      if (status === "queued" || status === "reading") return 1500;
      // A live chat changes by itself: look again now and then.
      return query.state.data?.live ? 20_000 : false;
    },
  });
  const kept = history.data?.messages ?? 0;
  const shared = useQuery({
    // Counted again when the kept messages change.
    queryKey: ["chat-shared", id, kept, history.data?.synced_at],
    queryFn: () => getChatShared(id),
    enabled: kept > 0,
    placeholderData: (before) => before,
  });
  const sync = useMutation({
    mutationFn: () => syncChatHistory(id),
    onSuccess: (data) => queryClient.setQueryData(["chat-history", id], data),
  });
  const name = partner.data?.name ?? "them";
  const data = history.data;
  // One sync at a time. The button's disabled state arrives a render after
  // the tap, so a second tap in between is stopped here.
  const syncing = React.useRef(false);
  const reading = data?.status === "queued" || data?.status === "reading";
  const startSync = () => {
    if (syncing.current || sync.isPending || reading) return;
    syncing.current = true;
    sync.mutate(undefined, {
      onSettled: () => {
        syncing.current = false;
      },
    });
  };

  return (
    <div className="page page-wide flex flex-col">
      <header className="flex items-center justify-between pb-6 lg:justify-start lg:gap-4">
        <Link
          href={`/partners/${id}`}
          aria-label={`Back to ${name}`}
          className="flex h-11 w-11 items-center justify-center rounded-full bg-card shadow-sm transition-colors hover:bg-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          <ArrowLeft className="h-5 w-5" aria-hidden="true" />
        </Link>
        <span className="text-xs font-bold uppercase tracking-[0.2em] text-muted-foreground">
          Chat history
        </span>
        <span className="h-11 w-11" aria-hidden="true" />
      </header>

      <h1 className="font-serif text-3xl font-bold leading-tight md:text-4xl">
        Sync history with <span className="text-primary">{name}</span>
      </h1>
      <p className="mt-3 max-w-prose text-base leading-relaxed text-muted-foreground">
        The more of your chat Diadi has, the better it can help you prepare. Only you see it.
      </p>

      {history.error && (
        <p role="alert" className="mt-8 text-sm text-destructive">
          {parseError(history.error).message}
        </p>
      )}
      {data && !data.enabled && (
        <p className="mt-8 rounded-[2rem] border border-dashed border-border p-6 text-center text-sm text-muted-foreground">
          Bringing chats in is switched off on this Diadi.
        </p>
      )}

      {data && data.enabled && (
        <div className="mt-8 grid grid-cols-1 gap-4 lg:grid-cols-[minmax(0,7fr)_minmax(0,5fr)] lg:items-start lg:gap-x-10">
          <div className="min-w-0">
            <WhatsAppCard
              history={data}
              syncing={sync.isPending}
              onSync={startSync}
            />
            {sync.error && (
              <p role="alert" className="mt-3 text-sm text-destructive">
                {parseError(sync.error).message}
              </p>
            )}
            {kept > 0 && shared.data && <SharedCard shared={shared.data} name={name} />}
          </div>

          <div className="min-w-0">
            <Link
              href={`/partners/${id}/history/export`}
              className="flex items-center gap-4 rounded-[2rem] border border-border/60 bg-card p-5 transition-colors hover:bg-muted/40 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
            >
              <span className="flex h-12 w-12 shrink-0 items-center justify-center rounded-full bg-muted text-foreground">
                <FileText className="h-6 w-6" aria-hidden="true" />
              </span>
              <span className="min-w-0 flex-1">
                <span className="block text-lg font-bold">
                  {!data.from_phone && data.exported_at ? "Add a newer export" : "Add a chat export"}
                </span>
                <span className="block text-sm text-muted-foreground">
                  {data.from_phone
                    ? "For messages from before your phone was linked."
                    : `Export your WhatsApp chat with ${name} and add it here.`}
                </span>
              </span>
            </Link>

            <p className="mt-8 flex gap-3 px-1 lg:mt-6 text-sm leading-relaxed text-muted-foreground">
              <ShieldCheck className="mt-0.5 h-5 w-5 shrink-0 text-primary" aria-hidden="true" />
              Diadi keeps these messages encrypted on its server, and only you see what it makes of
              them. {name === "them" ? "They aren't" : `${name} isn't`} told. Remove{" "}
              {name === "them" ? "them" : name} and Diadi deletes the messages.
            </p>
          </div>
        </div>
      )}
    </div>
  );
}

function WhatsAppCard({
  history,
  syncing,
  onSync,
}: {
  history: ChatHistory;
  syncing: boolean;
  onSync: () => void;
}) {
  const reading = history.status === "queued" || history.status === "reading";
  const kept = history.messages > 0;
  return (
    <section
      aria-label="WhatsApp"
      className="rounded-[2rem] border border-primary/20 bg-card p-6 shadow-[0_8px_30px_rgba(0,0,0,0.06)]"
    >
      <div className="flex items-center gap-4">
        <span className="flex h-12 w-12 shrink-0 items-center justify-center rounded-full bg-[#25D366]/15 text-[#128C4A]">
          <MessageCircle className="h-6 w-6" aria-hidden="true" />
        </span>
        <div className="min-w-0 flex-1">
          <p className="text-lg font-bold">WhatsApp</p>
          <p className="text-sm text-muted-foreground">{syncLine(history)}</p>
        </div>
        {(history.from_phone || kept) && (
          <span
            className="inline-flex items-center gap-1.5 rounded-full bg-primary/10 px-3 py-1 text-xs font-bold uppercase tracking-wider text-secondary"
            data-testid="chat-source"
          >
            {history.live && (
              <span aria-hidden="true" className="h-2 w-2 rounded-full bg-status-active" />
            )}
            {history.live ? "Live" : history.from_phone ? "From your phone" : "From export"}
          </span>
        )}
      </div>

      <div className="mt-6 flex items-end justify-between gap-4">
        <div>
          <p className="font-serif text-4xl font-bold" data-testid="messages-kept">
            {history.messages.toLocaleString()}
          </p>
          <p className="text-sm text-muted-foreground">
            {history.messages === 1 ? "message kept" : "messages kept"}
          </p>
        </div>
        {history.oldest_at && (
          <p className="text-right text-sm text-muted-foreground">
            Back to
            <br />
            <span className="font-semibold text-foreground">{longDate(history.oldest_at)}</span>
          </p>
        )}
      </div>

      {history.live && (
        <p className="mt-4 text-sm text-muted-foreground" data-testid="chat-live">
          Diadi keeps this chat current by itself: new messages from either of you arrive within a
          few minutes. Nothing to press.
        </p>
      )}

      {history.can_sync && (
        <button
          type="button"
          onClick={onSync}
          disabled={syncing || reading}
          className="mt-6 flex min-h-12 w-full items-center justify-center gap-2 rounded-full bg-foreground px-6 text-base font-bold text-background transition-transform hover:scale-[1.01] active:scale-[0.99] disabled:cursor-not-allowed disabled:opacity-60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2"
        >
          {syncing || reading ? (
            <Loader2 className="h-5 w-5 animate-spin" aria-hidden="true" />
          ) : (
            <RefreshCw className="h-5 w-5" aria-hidden="true" />
          )}
          {reading ? "Syncing…" : "Sync again"}
        </button>
      )}
    </section>
  );
}

const SHARED = [
  ...MEDIA.map(({ kind, one }) => ({ what: kind, many: `${one[0]!.toUpperCase()}${one.slice(1)}s` })),
  { what: "reactions", many: "Reactions" },
] as const;

/** Photos, voice notes, reactions and so on, counted for each of you. */
function SharedCard({ shared, name }: { shared: ChatShared; name: string }) {
  const rows = SHARED.filter(({ what }) => shared.from_you[what] + shared.from_them[what] > 0);
  if (rows.length === 0) return null;
  const them = name === "them" ? "Them" : name;
  const number = "py-1.5 pl-4 text-right font-semibold tabular-nums";
  return (
    <section
      aria-labelledby="shared-title"
      data-testid="chat-shared"
      className="mt-4 rounded-[2rem] border border-border/60 bg-card p-6"
    >
      <h2 id="shared-title" className="text-lg font-bold">
        Photos, voice notes and more
      </h2>
      <p className="mt-1 text-sm text-muted-foreground">Only counted. Diadi never opens a file.</p>
      <table className="mt-4 w-full text-sm">
        <thead className="text-muted-foreground">
          <tr>
            <th scope="col" className="sr-only">
              Kind
            </th>
            <th scope="col" className="w-20 pb-1 pl-4 text-right font-normal">
              You
            </th>
            <th
              scope="col"
              className="w-28 pb-1 pl-4 text-right font-normal [overflow-wrap:anywhere]"
            >
              {them}
            </th>
          </tr>
        </thead>
        <tbody>
          {rows.map(({ what, many }) => (
            <tr key={what} className="border-t border-border/60">
              <th scope="row" className="py-1.5 text-left font-normal">
                {many}
              </th>
              <td className={number}>{shared.from_you[what].toLocaleString()}</td>
              <td className={number}>{shared.from_them[what].toLocaleString()}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <details className="mt-3 text-sm">
        <summary className="flex min-h-11 cursor-pointer items-center rounded font-semibold text-primary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">
          Day by day
        </summary>
        <ul className="max-h-80 divide-y divide-border/60 overflow-y-auto">
          {shared.days.map((day) => (
            <li key={day.date} className="py-2">
              <p className="font-semibold">{longDate(`${day.date}T00:00:00`)}</p>
              <SharedLine who="You" counts={day.from_you} />
              <SharedLine who={them} counts={day.from_them} />
            </li>
          ))}
        </ul>
      </details>
    </section>
  );
}

function SharedLine({ who, counts }: { who: string; counts: SharedCounts }) {
  const said = [filesOf(counts), counts.reactions > 0 ? plural(counts.reactions, "reaction") : ""]
    .filter(Boolean)
    .join(", ");
  if (!said) return null;
  return (
    <p className="text-muted-foreground [overflow-wrap:anywhere]">
      {who}: {said}
    </p>
  );
}

function syncLine(history: ChatHistory): string {
  if (history.status === "queued" || history.status === "reading") return "Syncing now…";
  if (history.status === "failed") return "The last sync couldn't read this chat.";
  if (!history.from_phone && history.exported_at) {
    return exportAge(history.exported_at, history.newest_at);
  }
  if (!history.synced_at) return history.from_phone ? "Not synced yet" : "No messages yet";
  return `Last synced ${sinceWords(history.synced_at)}`;
}

function sinceWords(iso: string): string {
  const minutes = Math.floor((Date.now() - new Date(iso).getTime()) / 60_000);
  if (minutes < 1) return "just now";
  if (minutes < 60) return `${minutes} min ago`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `${hours} h ago`;
  return `on ${longDate(iso)}`;
}

function longDate(iso: string): string {
  return new Date(iso).toLocaleDateString(undefined, {
    day: "numeric",
    month: "long",
    year: "numeric",
  });
}
