"use client";

import * as React from "react";
import Link from "next/link";
import {
  Activity,
  CalendarClock,
  CalendarHeart,
  Eye,
  Flag,
  HeartHandshake,
  Lightbulb,
  MessageCircle,
  PenLine,
  Phone,
  Radio,
} from "lucide-react";
import { cn } from "@/lib/utils";
import { PartnerAvatar } from "@/components/partners";
import { GOAL_DRAFT_KEY } from "@/components/partners/analysis";
import { since } from "@/components/partners/profile";
import { firstNameOf, WRITE_ABOUT_KEY, writePath } from "@/components/write/suggestions";
import type { ComingUpItem } from "@/lib/api/types";
import { daysBetween, startOfDay, type Placed } from "./order";

const BUTTON =
  "inline-flex min-h-11 items-center justify-center gap-2 rounded-full px-5 text-sm font-bold transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2";
const MAIN = "bg-primary/10 text-secondary hover:bg-primary/20";
/** One part of a card's first line, with a dot before it. */
const PART =
  "relative pl-4 [overflow-wrap:anywhere] before:absolute before:left-1.5 before:top-[9px] before:h-[3px] before:w-[3px] before:rounded-full before:bg-muted-foreground";
const QUIET = "px-3 font-semibold text-muted-foreground hover:text-foreground hover:underline";

function clock(d: Date): string {
  return d.toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" });
}

function dayWords(when: Date, now: Date): string {
  const days = daysBetween(now, when);
  if (days === 0) return "Today";
  if (days === 1) return "Tomorrow";
  return when.toLocaleDateString(undefined, {
    weekday: "long",
    day: "numeric",
    month: "short",
    ...(when.getFullYear() === now.getFullYear() ? {} : { year: "numeric" }),
  });
}

/** "every 3 days", "every 2 weeks": how often you two are usually in touch. */
function often(days: number): string {
  const every = (n: number, unit: string) => (n <= 1 ? `every ${unit}` : `every ${n} ${unit}s`);
  if (days < 1.5) return "most days";
  if (days < 7) return every(Math.round(days), "day");
  if (days < 45) return `about ${every(Math.round(days / 7), "week")}`;
  return `about ${every(Math.round(days / 30), "month")}`;
}

function callState({ stage, talk_status, partner_name }: ComingUpItem): string {
  if (stage === "asked") return "The time you agreed. The call isn't set up yet.";
  if (talk_status === "pending_consent") return `Waiting for ${partner_name} to accept`;
  if (talk_status === "paused") return "Paused";
  if (talk_status === "draft") return "Not sent yet";
  if (stage === "live") return "The call is on";
  return "Ready to start";
}

interface Words {
  icon: React.ElementType;
  /** What kind of thing it is and when. */
  when: string;
  title: string;
  /** Their own words, shown as a quote. */
  quote?: string;
  detail?: string;
}

function wordsFor({ item, when }: Placed, now: Date): Words {
  const first = firstNameOf(item.partner_name);
  switch (item.type) {
    case "safety":
      // Says little to someone else glancing at the screen: their page has the rest.
      return {
        icon: Eye,
        when: item.status_label ?? "",
        title: `Something in your chat with ${first} is worth reading yourself`,
        detail: `${first}'s page says why.`,
      };
    case "call":
      return {
        icon: item.stage === "live" ? Radio : CalendarClock,
        when:
          item.stage === "live" || !when
            ? "Happening now"
            : `${dayWords(when, now)}, ${clock(when)}`,
        title: item.title ?? "A call",
        detail: callState(item),
      };
    case "date":
      return {
        icon: CalendarHeart,
        when: when ? dayWords(when, now) : "",
        title: item.title ?? "",
        detail: item.yearly ? "Every year" : undefined,
      };
    case "unsettled":
      return { icon: HeartHandshake, when: item.status_label ?? "", title: item.reason ?? "" };
    case "drifting": {
      const usual = often(item.usual_days ?? 1);
      const last = item.last_at ? since(item.last_at) : "a while ago";
      const detail =
        item.by === "call"
          ? `You two usually have a call ${usual}. The last one was ${last}.`
          : `You two are usually in touch ${usual}. The last time was ${last}.`;
      // A tense exchange before the silence comes first: it is why this card
      // is above the others.
      if (item.status_label && item.reason) {
        return { icon: HeartHandshake, when: item.status_label, title: item.reason, detail };
      }
      return {
        icon: Activity,
        when: "Longer than usual",
        title: `It's been quiet with ${first}`,
        detail,
      };
    }
    case "insight":
      return { icon: Lightbulb, when: "New from your chat", title: item.title ?? "" };
    default:
      if (item.kind === "goal") {
        return {
          icon: Flag,
          when: item.at ? `Your goal, set ${since(item.at)}` : "Your goal",
          title: item.title ?? "",
        };
      }
      if (item.kind === "request") {
        return {
          icon: Phone,
          when: item.at ? `Asked ${since(item.at)}` : "Asked",
          title: `${first} asked for a call`,
          detail: item.title ?? undefined,
        };
      }
      if (item.today) {
        return {
          icon: MessageCircle,
          when: "For today",
          title: `${first}'s message is about today`,
          quote: item.title ?? undefined,
        };
      }
      return {
        icon: MessageCircle,
        when: item.at ? `Sent ${since(item.at)}` : "Unanswered",
        title: `You haven't answered ${first}`,
        quote: item.title ?? undefined,
      };
  }
}

interface Action {
  key: string;
  href: string;
  label: string;
  name: string;
  icon?: React.ElementType;
  /** What it's about goes in this tab's storage, never in the address: it can
   * come from your chat. */
  carry?: { key: string; about: string | null };
}

/**
 * Where an item leads. Writing comes first, since most things only need a
 * message; a call comes first when the read says this one needs it (as
 * components/partners/write-or-call.tsx). A planned call leads to that call.
 * Where someone may not be safe, only their page: nothing to write or plan.
 */
function actionsFor(item: ComingUpItem, now: Date): Action[] {
  const first = firstNameOf(item.partner_name);
  if (item.type === "safety") {
    return [
      {
        key: "page",
        href: `/partners/${encodeURIComponent(item.partner_id)}`,
        label: "See why",
        name: `See why ${first} needs a look`,
      },
    ];
  }
  const about =
    item.type === "date" || item.kind === "goal" ? (item.title ?? null) : null;
  const write: Action = {
    key: "write",
    href: writePath(item.partner_id, item.suggestion_id ?? undefined),
    label: item.kind === "message" ? "Reply" : "Write",
    name: item.kind === "message" ? `Reply to ${first}` : `Write to ${first}`,
    icon: PenLine,
    carry: { key: WRITE_ABOUT_KEY(item.partner_id), about },
  };
  const planned = item.kind === "goal" || item.kind === "request" ? item.open_path : null;
  const call: Action = {
    key: "call",
    href: planned ?? `/talks/new?partner=${encodeURIComponent(item.partner_id)}`,
    label: "Call",
    name: item.kind === "request" ? `See ${first}'s request` : `Plan a call with ${first}`,
    icon: Phone,
    carry: planned
      ? undefined
      : { key: GOAL_DRAFT_KEY(item.partner_id), about: null },
  };
  if (item.kind === "request") call.label = "See the request";
  if (item.type === "call") {
    const today = item.at ? daysBetween(now, new Date(item.at)) === 0 : false;
    const join = item.stage === "live" || (today && item.talk_status === "ready");
    const open: Action = {
      key: "open",
      href: item.open_path ?? "/talks",
      label: join ? "Join" : item.stage === "asked" ? "See the request" : "Open call",
      name: join ? `Join the call with ${first}` : `Open the call with ${first}`,
      icon: Phone,
    };
    return item.can_write ? [open, write] : [open];
  }
  if (!item.can_write) return [call];
  return item.way === "call" || item.kind === "request" ? [call, write] : [write, call];
}

export function ComingUpCard({
  placed,
  now,
  area,
  onSeen,
}: {
  placed: Placed;
  now: Date;
  /** In the feed: which area it belongs to. In an area, the row says it. */
  area?: string;
  /** For an insight: you've seen it, so it needn't be listed again. `card` when
   * the button that says so was pressed, which goes with it. */
  onSeen?: (card?: Element | null) => void;
}) {
  const { item } = placed;
  const words = wordsFor(placed, now);
  const actions = actionsFor(item, now);
  const Icon = words.icon;
  // "For today" and "New from your chat" say it already.
  // Nor is a safety card one of an area's things: it comes before them all.
  const said =
    item.type === "insight" || item.type === "safety" || item.today || words.when === area;
  const soon =
    item.type === "safety" ||
    Boolean(item.today) ||
    item.stage === "live" ||
    (placed.when !== null && startOfDay(placed.when) <= startOfDay(now));
  const go = (action: Action) => {
    onSeen?.();
    if (!action.carry) return;
    try {
      const { key, about } = action.carry;
      if (about) window.sessionStorage.setItem(key, about);
      else window.sessionStorage.removeItem(key);
    } catch {
      // Private browsing without storage: it just starts empty.
    }
  };
  return (
    <article
      aria-label={`${words.title}, ${item.partner_name}`}
      data-testid={item.today ? "coming-up-today" : `coming-up-${item.type}`}
      className={cn(
        "rounded-[24px] bg-card p-5 shadow-card sm:flex sm:items-center sm:gap-5",
        (item.today || item.type === "safety") && "ring-2 ring-primary/40",
      )}
    >
      <div className="flex min-w-0 flex-1 gap-4">
        <Link
          href={`/partners/${encodeURIComponent(item.partner_id)}`}
          aria-label={`Open ${item.partner_name}'s page`}
          className="h-12 w-12 shrink-0 rounded-full focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2"
        >
          <PartnerAvatar
            partnerId={item.partner_id}
            name={item.partner_name}
            hasPhoto={item.has_photo}
            className="h-12 w-12 text-lg"
          />
        </Link>
        <div className="min-w-0 flex-1">
          <div className="flex items-start gap-0.5 text-sm text-muted-foreground">
            <Icon className={cn("mt-0.5 h-4 w-4 shrink-0", soon && "text-primary")} aria-hidden="true" />
            {/* Cuts off the dot of whichever part starts a line. */}
            <div className="min-w-0 overflow-hidden">
              <p className="-ml-3 flex flex-wrap">
                {area && !said && (
                  <span className={cn(PART, "font-semibold text-foreground")} data-testid="coming-up-area">
                    {area}
                  </span>
                )}
                <span
                  className={cn(PART, "font-semibold", soon && "text-primary")}
                  data-testid="coming-up-when"
                >
                  {words.when}
                </span>
                <span className={PART}>{item.partner_name}</span>
              </p>
            </div>
          </div>
          <h3 className="mt-1 font-serif text-lg font-semibold leading-snug [overflow-wrap:anywhere]">
            {words.title}
          </h3>
          {words.quote && (
            <p className="mt-1 text-sm leading-relaxed [overflow-wrap:anywhere]">
              &ldquo;{words.quote}&rdquo;
            </p>
          )}
          {words.detail && (
            <p className="mt-1 text-sm leading-relaxed text-muted-foreground [overflow-wrap:anywhere]">
              {words.detail}
            </p>
          )}
        </div>
      </div>
      <div className="mt-4 flex flex-wrap items-center gap-1 pl-16 sm:mt-0 sm:shrink-0 sm:pl-0">
        {actions.map((action, index) => (
          <Link
            key={action.key}
            href={action.href}
            aria-label={action.name}
            onClick={() => go(action)}
            className={cn(BUTTON, index === 0 ? MAIN : QUIET)}
          >
            {index === 0 && action.icon && (
              <action.icon className="h-4 w-4 shrink-0" aria-hidden="true" />
            )}
            {action.label}
          </Link>
        ))}
        {onSeen && (
          <button
            type="button"
            onClick={(event) => onSeen(event.currentTarget.closest("li"))}
            className={cn(BUTTON, QUIET)}
          >
            Got it
          </button>
        )}
      </div>
    </article>
  );
}
