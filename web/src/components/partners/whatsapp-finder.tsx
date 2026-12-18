"use client";

import * as React from "react";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { ChevronRight, Loader2, Lock, MessageCircle, Plus, X } from "lucide-react";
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

const FIRST_SHOWN = 6;
const MORE = 20;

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
 * The people on the linked WhatsApp, for the Add a Partner screen: recent
 * chats first, then saved contacts. Only this Diadi's WhatsApp owner gets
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

  const people = React.useMemo(() => {
    const query = plain(typed);
    // Nothing typed: the people you could still add. Typing also finds those
    // already in, so you see they're there instead of adding them twice.
    if (!query) return everyone.filter((p) => !p.partnerId);
    return everyone
      .map((person) => ({ person, rank: matchRank(person.name, query) }))
      .filter((m): m is { person: WhatsAppPerson; rank: number } => m.rank !== null)
      .sort((a, b) => a.rank - b.rank)
      .map((m) => m.person);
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
    people,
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

export const LISTBOX_ID = "whatsapp-people";
export const optionId = (index: number) => `whatsapp-person-${index}`;

/** How many rows to show, starting over whenever what was typed changes. */
export function useShownCount(typed: string) {
  const [extra, setExtra] = React.useState({ typed, count: 0 });
  const count = FIRST_SHOWN + (extra.typed === typed ? extra.count : 0);
  return {
    count,
    showMore: () => setExtra({ typed, count: count - FIRST_SHOWN + MORE }),
  };
}

interface WhatsAppFinderProps {
  found: ReturnType<typeof useWhatsAppPeople>;
  typed: string;
  shown: WhatsAppPerson[];
  active: number;
  onPick: (person: WhatsAppPerson) => void;
  onShowMore: () => void;
}

/**
 * The list under the name: who you could add from WhatsApp, narrowed as you
 * type. Rows follow the Stitch "Select WhatsApp History" cards
 * (partner_profile_david_17).
 */
export function WhatsAppFinder({
  found,
  typed,
  shown,
  active,
  onPick,
  onShowMore,
}: WhatsAppFinderProps) {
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
  const rest = found.people.length - shown.length;
  return (
    <section className="mt-8" aria-labelledby="whatsapp-people-heading">
      <div className="flex flex-wrap items-baseline justify-between gap-x-3 px-1">
        <h2 id="whatsapp-people-heading" className="font-serif text-lg font-bold">
          {searching ? "From your WhatsApp" : "Not in Diadi yet"}
        </h2>
        <Link
          href="/partners/import"
          className="inline-flex min-h-11 items-center text-sm font-bold text-secondary hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          Pick several
        </Link>
      </div>

      {shown.length > 0 && (
        <ul
          id={LISTBOX_ID}
          role="listbox"
          aria-label="People from your WhatsApp"
          className="mt-2 space-y-2"
        >
          {shown.map((person, index) => (
            <li
              key={person.chatId}
              id={optionId(index)}
              role="option"
              aria-selected={index === active}
              // Keeps the keyboard up and the focus in the name field.
              onMouseDown={(event) => event.preventDefault()}
              onClick={() => onPick(person)}
              className={cn(
                "flex min-h-16 cursor-pointer items-center gap-4 rounded-2xl border bg-card px-4 py-3 shadow-card transition-colors hover:border-primary/40",
                index === active ? "border-primary/60 ring-2 ring-primary/20" : "border-transparent",
              )}
            >
              <Initial name={person.name} />
              <span className="min-w-0 flex-1">
                <span className="block truncate font-bold">{person.name}</span>
                <span className="block text-sm text-muted-foreground">{personLine(person)}</span>
              </span>
              {person.partnerId ? (
                <ChevronRight className="h-5 w-5 shrink-0 text-muted-foreground" aria-hidden="true" />
              ) : (
                <Plus className="h-5 w-5 shrink-0 text-primary" aria-hidden="true" />
              )}
            </li>
          ))}
        </ul>
      )}

      {rest > 0 && (
        <button
          type="button"
          onClick={onShowMore}
          className="mt-2 flex min-h-11 w-full items-center justify-center rounded-full text-sm font-bold text-secondary hover:bg-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          Show more ({rest})
        </button>
      )}

      <div role="status" className="px-1 text-sm text-muted-foreground">
        {found.loading ? (
          <p className="mt-3 flex items-center gap-2">
            <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
            Looking through your WhatsApp…
          </p>
        ) : found.people.length === 0 && !found.error ? (
          <p className="mt-3">
            {searching
              ? "Nobody by that name in your recent chats or saved contacts. You can still add them yourself."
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

/** The person picked, in place of the list, and what happens next. */
export function PickedPerson({
  person,
  disabled,
  onClear,
}: {
  person: WhatsAppPerson;
  disabled: boolean;
  onClear: () => void;
}) {
  const first = person.name.split(/\s+/)[0];
  return (
    <section
      aria-label="Picked from WhatsApp"
      className="mt-8 rounded-2xl border border-primary/30 bg-card p-5 shadow-card"
    >
      <div className="flex items-center gap-4">
        <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-primary/10 text-primary">
          <MessageCircle className="h-5 w-5" aria-hidden="true" />
        </span>
        <div className="min-w-0 flex-1">
          <p className="truncate font-bold">From your WhatsApp</p>
          <p className="text-sm text-muted-foreground">{personLine(person)}</p>
        </div>
        <button
          type="button"
          onClick={onClear}
          disabled={disabled}
          aria-label={`Don't use ${person.name} from WhatsApp`}
          className="-mr-2 flex h-11 w-11 shrink-0 items-center justify-center rounded-full hover:bg-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-50"
        >
          <X className="h-5 w-5" aria-hidden="true" />
        </button>
      </div>
      <p className="mt-4 flex gap-2 text-sm leading-relaxed text-muted-foreground">
        <Lock className="mt-0.5 h-4 w-4 shrink-0 text-primary" aria-hidden="true" />
        <span>
          Next, Diadi brings in both sides of your chat with {first}, keeps it encrypted on its
          server, and fills in the rest from it. Only you see it, and {first} isn&apos;t told.
        </span>
      </p>
    </section>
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
  if (person.partnerId) return "Already in Diadi";
  if (!person.lastAt) return "In your contacts";
  const then = new Date(person.lastAt);
  const days = Math.floor((Date.now() - then.getTime()) / 86_400_000);
  if (days <= 0) return "Last message today";
  if (days === 1) return "Last message yesterday";
  if (days < 7) return `Last message ${days} days ago`;
  return `Last message ${then.toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" })}`;
}
