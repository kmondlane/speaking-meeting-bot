"use client";

import * as React from "react";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { Check, ChevronRight, Loader2, Lock, MessageCircle, Minus } from "lucide-react";
import { cn } from "@/lib/utils";
import { getWhatsAppLink, listWhatsAppChats, listWhatsAppContacts, parseError } from "@/lib/api";

/** Someone from the linked WhatsApp: a recent chat, or a saved contact. */
export interface WhatsAppPerson {
  chatId: string;
  name: string;
  /** Last message, ISO 8601; null for a contact without a recent chat. */
  lastAt: string | null;
  /** Already in Diadi as this partner. */
  partnerId: string | null;
}

/** How many people load at a time. */
const PAGE = 10;
/** People already in Diadi who match what was typed: enough to spot them. */
const KNOWN_SHOWN = 3;

function plain(text: string): string {
  return text
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .trim();
}

/** Names starting with what was typed, then any word starting with it, then the rest. */
function matchRank(name: string, typed: string): number | null {
  const at = plain(name);
  if (at.startsWith(typed)) return 0;
  if (at.split(/[\s\-'.(]+/).some((word) => word.startsWith(typed))) return 1;
  return at.includes(typed) ? 2 : null;
}

/**
 * The people on the linked WhatsApp who aren't in Diadi yet, for the Add a
 * Partner screen: recent chats first, then saved contacts. Only this Diadi's WhatsApp owner gets
 * any; for everyone else the state is "off" and nothing shows.
 */
export function useWhatsAppPeople(typed: string) {
  const link = useQuery({ queryKey: ["whatsapp-link"], queryFn: getWhatsAppLink, retry: false });
  const linked = Boolean(link.data?.can_link && link.data.state === "linked");
  const chats = useQuery({
    queryKey: ["whatsapp-chats"],
    queryFn: listWhatsAppChats,
    enabled: linked,
    retry: false,
    // Someone may have been added or removed elsewhere since.
    refetchOnMount: "always",
  });
  // After the chats, so a small gateway isn't asked for both at once.
  const contacts = useQuery({
    queryKey: ["whatsapp-contacts"],
    queryFn: listWhatsAppContacts,
    enabled: linked && !chats.isLoading,
    retry: false,
    refetchOnMount: "always",
  });

  const everyone = React.useMemo(() => {
    const fromChats: WhatsAppPerson[] = (chats.data?.chats ?? []).map((c) => ({
      chatId: c.chat_id,
      name: c.name,
      lastAt: c.last_at,
      partnerId: c.partner_id,
    }));
    const seen = new Set(fromChats.map((p) => p.chatId));
    const fromContacts: WhatsAppPerson[] = (contacts.data?.contacts ?? [])
      .filter((c) => !seen.has(c.chat_id) && !(c.other_id && seen.has(c.other_id)))
      .map((c) => ({ chatId: c.chat_id, name: c.name, lastAt: null, partnerId: c.partner_id }));
    return [...fromChats, ...fromContacts];
  }, [chats.data, contacts.data]);

  const { people, known } = React.useMemo(() => {
    const query = plain(typed);
    const matches = query
      ? everyone
          .map((person) => ({ person, rank: matchRank(person.name, query) }))
          .filter((m): m is { person: WhatsAppPerson; rank: number } => m.rank !== null)
          .sort((a, b) => a.rank - b.rank)
          .map((m) => m.person)
      : everyone;
    return {
      people: matches.filter((p) => !p.partnerId),
      // Only when looking for someone: you see they're in already, instead
      // of adding them twice.
      known: query ? matches.filter((p) => p.partnerId) : [],
    };
  }, [everyone, typed]);

  // Bringing chats in is switched off here, or has no key: nothing to offer.
  const chatsError = chats.error ? parseError(chats.error) : null;
  const unavailable = chatsError?.status === 404 || chatsError?.status === 503;

  return {
    state: linked && !unavailable
      ? ("linked" as const)
      : unavailable || !link.data?.can_link || link.data.state === "off"
        ? ("off" as const)
        : link.data.state === "unreachable"
          ? ("unreachable" as const)
          : ("not_linked" as const),
    /** Who you could add, narrowed to what was typed. */
    people,
    /** Who matches what was typed and is in Diadi already. */
    known,
    /** Every person on the phone, whatever was typed. */
    everyone,
    /** Nobody on the phone to offer at all, in Diadi or not. */
    nobody: everyone.length === 0,
    loading: chats.isLoading || contacts.isLoading,
    error:
      chatsError?.message ??
      (contacts.error ? "Your saved contacts couldn't be loaded, so only recent chats show." : null),
    retry: () => {
      if (chats.error) void chats.refetch();
      if (contacts.error) void contacts.refetch();
    },
  };
}

/** How many rows to show, starting over whenever what was typed changes. */
export function useShownCount(typed: string) {
  const [extra, setExtra] = React.useState({ typed, count: 0 });
  const count = PAGE + (extra.typed === typed ? extra.count : 0);
  return {
    count,
    showMore: () => setExtra({ typed, count: count }),
  };
}

/**
 * Who is ticked. Kept while you search and load more, so you can tick people
 * from several searches. Someone added elsewhere meanwhile drops out.
 */
export function usePickedPeople(everyone: WhatsAppPerson[]) {
  const [ids, setIds] = React.useState<ReadonlySet<string>>(new Set());
  const picked = React.useMemo(
    () => everyone.filter((p) => !p.partnerId && ids.has(p.chatId)),
    [everyone, ids],
  );
  return {
    picked,
    has: (person: WhatsAppPerson) => ids.has(person.chatId),
    set: (people: WhatsAppPerson[], on: boolean) =>
      setIds((now) => {
        const next = new Set(now);
        for (const { chatId } of people) {
          if (on) next.add(chatId);
          else next.delete(chatId);
        }
        return next;
      }),
    clear: () => setIds(new Set()),
  };
}

interface WhatsAppFinderProps {
  found: ReturnType<typeof useWhatsAppPeople>;
  picks: ReturnType<typeof usePickedPeople>;
  typed: string;
  disabled: boolean;
}

/**
 * The list under the name: who you could add from WhatsApp, narrowed as you
 * type and loaded ten at a time. Tick people one by one, everyone loaded so
 * far, or everyone there is. Rows follow the Stitch "Select WhatsApp
 * History" cards (partner_profile_david_17).
 */
export function WhatsAppFinder({ found, picks, typed, disabled }: WhatsAppFinderProps) {
  const rows = useShownCount(typed);
  const list = React.useRef<HTMLUListElement>(null);
  // The first row just loaded: the button that loaded it may be gone.
  const focusRow = React.useRef<number | null>(null);
  React.useEffect(() => {
    if (focusRow.current === null) return;
    const row = list.current?.children[focusRow.current]?.querySelector("button");
    focusRow.current = null;
    row?.focus({ preventScroll: true });
  }, [rows.count]);

  if (found.state === "off") return null;
  if (found.state === "unreachable") {
    return (
      <p role="status" className="mt-8 px-1 text-sm text-muted-foreground">
        WhatsApp can&apos;t be reached right now. You can still add them yourself.
      </p>
    );
  }
  if (found.state === "not_linked") {
    return (
      <Link
        href="/account#whatsapp"
        className="mt-8 flex items-center gap-4 rounded-2xl border-2 border-dashed border-primary/30 p-4 transition-colors hover:border-primary/60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
      >
        <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-primary/10 text-primary">
          <MessageCircle className="h-5 w-5" aria-hidden="true" />
        </span>
        <span className="min-w-0 flex-1">
          <span className="block font-bold">Link WhatsApp</span>
          <span className="block text-sm text-muted-foreground">
            Then pick people from your chats and contacts here.
          </span>
        </span>
        <ChevronRight className="h-5 w-5 shrink-0 text-muted-foreground" aria-hidden="true" />
      </Link>
    );
  }

  const searching = typed.trim() !== "";
  const total = found.people.length;
  const shown = found.people.slice(0, rows.count);
  const rest = total - shown.length;
  const ticked = shown.filter(picks.has).length;
  const allShown = shown.length > 0 && ticked === shown.length;
  const allPeople = total > 0 && found.people.every(picks.has);
  return (
    <section className="mt-8" aria-labelledby="whatsapp-people-heading">
      <div className="flex min-h-11 flex-wrap items-center justify-between gap-x-3 px-1">
        <h2 id="whatsapp-people-heading" className="font-serif text-lg font-bold">
          {searching ? "From your WhatsApp" : "Not in Diadi yet"}
        </h2>
        {picks.picked.length > 0 && (
          <p className="flex items-center gap-1 text-sm text-muted-foreground">
            {picks.picked.length.toLocaleString()} picked
            <button type="button" onClick={picks.clear} disabled={disabled} className={TEXT_BUTTON}>
              Clear
            </button>
          </p>
        )}
      </div>

      {shown.length > 0 && (
        <>
          <div className="mt-1 flex flex-wrap items-center justify-between gap-x-3">
            <button
              type="button"
              role="checkbox"
              aria-checked={allShown ? true : ticked > 0 ? "mixed" : false}
              disabled={disabled}
              onClick={() => picks.set(shown, !allShown)}
              className="flex min-h-11 items-center gap-2 rounded-full px-1 pr-2 text-sm font-bold hover:bg-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-60"
            >
              <Tick state={allShown ? "on" : ticked > 0 ? "some" : "off"} />
              {rest > 0 ? `Select ${shown.length} loaded` : `Select all ${shown.length}`}
            </button>
            {rest > 0 && (
              <button
                type="button"
                // Not before the contacts are in: "everyone" would miss them.
                disabled={disabled || found.loading || allPeople}
                onClick={() => picks.set(found.people, true)}
                className={TEXT_BUTTON}
              >
                {allPeople
                  ? `All ${total.toLocaleString()} selected`
                  : searching
                    ? `Select all ${total.toLocaleString()} matches`
                    : `Select everyone (${total.toLocaleString()})`}
              </button>
            )}
          </div>
          <ul ref={list} aria-label="People from your WhatsApp" className="mt-2 space-y-2">
            {shown.map((person) => {
              const on = picks.has(person);
              return (
                <li key={person.chatId}>
                  <button
                    type="button"
                    role="checkbox"
                    aria-checked={on}
                    disabled={disabled}
                    onClick={() => picks.set([person], !on)}
                    className={cn(
                      "flex min-h-16 w-full items-center gap-4 rounded-2xl border bg-card px-4 py-3 text-left shadow-card transition-colors hover:border-primary/40 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-60",
                      on ? "border-primary/60" : "border-transparent",
                    )}
                  >
                    <Initial name={person.name} />
                    <span className="min-w-0 flex-1">
                      <span className="block truncate font-bold">{person.name}</span>
                      <span className="block text-sm text-muted-foreground">
                        {personLine(person)}
                      </span>
                    </span>
                    <Tick state={on ? "on" : "off"} />
                  </button>
                </li>
              );
            })}
          </ul>
        </>
      )}

      {rest > 0 && (
        <button
          type="button"
          onClick={() => {
            focusRow.current = shown.length;
            rows.showMore();
          }}
          className="mt-2 flex min-h-11 w-full items-center justify-center rounded-full text-sm font-bold text-secondary hover:bg-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          Load {Math.min(PAGE, rest)} more
        </button>
      )}
      {total > PAGE && (
        <p role="status" className="mt-1 text-center text-sm text-muted-foreground">
          Showing {shown.length.toLocaleString()} of {total.toLocaleString()}
        </p>
      )}

      {found.known.slice(0, KNOWN_SHOWN).map((person) => (
        <Link
          key={person.chatId}
          href={`/partners/${person.partnerId}`}
          className="mt-2 flex min-h-11 items-center gap-2 rounded-full px-4 text-sm hover:bg-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          <span className="min-w-0 flex-1 truncate">
            <span className="font-bold">{person.name}</span>
            <span className="text-muted-foreground"> · Already in Diadi</span>
          </span>
          <ChevronRight className="h-5 w-5 shrink-0 text-muted-foreground" aria-hidden="true" />
        </Link>
      ))}

      <div role="status" className="px-1 text-sm text-muted-foreground">
        {found.loading ? (
          <p className="mt-3 flex items-center gap-2">
            <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
            Looking through your WhatsApp…
          </p>
        ) : total === 0 && found.known.length === 0 && !found.error ? (
          <p className="mt-3">
            {searching
              ? `Nobody by that name in your recent chats or saved contacts. ${
                  picks.picked.length > 0
                    ? "To add them yourself, clear who you've picked first."
                    : "You can still add them yourself."
                }`
              : found.nobody
                ? "No recent chats or saved contacts on this phone yet."
                : "Everyone in your recent chats and saved contacts is already in Diadi."}
          </p>
        ) : null}
      </div>
      {found.error && (
        <p role="alert" className="mt-3 px-1 text-sm text-muted-foreground">
          {found.error}{" "}
          <button
            type="button"
            onClick={found.retry}
            className="min-h-11 font-bold text-secondary hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          >
            Try again
          </button>
        </p>
      )}
    </section>
  );
}

/** What bringing in the people ticked means, said before it happens. */
export function PickedNote({ picked }: { picked: WhatsAppPerson[] }) {
  const only = picked.length === 1 ? picked[0] : undefined;
  const first = only?.name.split(/\s+/)[0];
  return (
    <p className="mt-6 flex gap-2 px-1 text-sm leading-relaxed text-muted-foreground">
      <Lock className="mt-0.5 h-4 w-4 shrink-0 text-primary" aria-hidden="true" />
      <span>
        {first
          ? `Next, Diadi brings in both sides of your chat with ${first}, keeps it encrypted on its server, and fills in the rest from it. Only you see it, and ${first} isn't told.`
          : "Next, Diadi brings in both sides of your chat with each person you picked, keeps them encrypted on its server, and reads each one for you, a few at a time. Only you see it, and nobody is told."}
      </span>
    </p>
  );
}

const TEXT_BUTTON =
  "inline-flex min-h-11 items-center rounded-full px-1 text-sm font-bold text-secondary hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:text-muted-foreground disabled:no-underline";

/** The box of a tick, drawn: the button around it says its state. */
function Tick({ state }: { state: "on" | "some" | "off" }) {
  return (
    <span
      aria-hidden="true"
      className={cn(
        "flex h-6 w-6 shrink-0 items-center justify-center rounded-md border-2",
        state === "off"
          ? "border-muted-foreground/50"
          : "border-primary bg-primary text-primary-foreground",
      )}
    >
      {state === "on" && <Check className="h-4 w-4" />}
      {state === "some" && <Minus className="h-4 w-4" />}
    </span>
  );
}

function Initial({ name }: { name: string }) {
  return (
    <span
      aria-hidden="true"
      className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-primary/15 font-serif text-lg font-semibold text-secondary"
    >
      {(Array.from(name.trim())[0] ?? "?").toUpperCase()}
    </span>
  );
}

function personLine(person: WhatsAppPerson): string {
  if (!person.lastAt) return "In your contacts";
  const then = new Date(person.lastAt);
  const days = Math.floor((Date.now() - then.getTime()) / 86_400_000);
  if (days <= 0) return "Last message today";
  if (days === 1) return "Last message yesterday";
  if (days < 7) return `Last message ${days} days ago`;
  return `Last message ${then.toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" })}`;
}
