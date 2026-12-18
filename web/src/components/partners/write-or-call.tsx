"use client";

import * as React from "react";
import Link from "next/link";
import { PenLine, Phone } from "lucide-react";
import { cn } from "@/lib/utils";
import type { PartnerSummary, StepWay } from "@/lib/api/types";
import { GOAL_DRAFT_KEY } from "@/components/partners/analysis";
import { firstNameOf, WRITE_ABOUT_KEY, writePath } from "@/components/write/suggestions";

/**
 * What to do about something with someone. Writing to them is the default: most
 * things only need a message (Kris, 2026-12-18). A call gets a button of its
 * own, first, only when Diadi's read says this needs one. Otherwise, where
 * there's room and the read didn't say a message is enough, it is a quiet link.
 *
 * When someone may be at risk (`either`), Diadi recommends neither: both
 * are there, alike, and nothing is said about which suits.
 *
 * What it's about goes along in this tab's storage, never in the address: it
 * can come from your chat.
 */
export function WriteOrCall({
  partner,
  about,
  way,
  either = false,
  small = false,
  className,
}: {
  partner: Pick<PartnerSummary, "id" | "name">;
  about?: string | null;
  way?: StepWay | null;
  either?: boolean;
  /** On a list of people, where the cards are small. */
  small?: boolean;
  className?: string;
}) {
  const first = firstNameOf(partner.name);
  const write = {
    key: "message",
    href: writePath(partner.id),
    storage: WRITE_ABOUT_KEY(partner.id),
    icon: PenLine,
    label: small ? "Write" : `Write to ${first}`,
    name: `Write to ${first}`,
  };
  const call = {
    key: "call",
    href: `/talks/new?partner=${encodeURIComponent(partner.id)}`,
    storage: GOAL_DRAFT_KEY(partner.id),
    icon: Phone,
    label: small ? "Call" : "Plan a call",
    name: `Plan a call with ${first}`,
  };
  const buttons = either ? [write, call] : way === "call" ? [call, write] : [write];
  const quietCall = !either && !way && !small;

  const carry = (key: string) => {
    try {
      if (about) window.sessionStorage.setItem(key, about);
      else window.sessionStorage.removeItem(key);
    } catch {
      // Private browsing without storage: it just starts empty.
    }
  };

  return (
    <div className={className}>
      {way === "call" && !either && (
        <p className="mb-2 text-sm text-muted-foreground" data-testid="step-way">
          This one goes better out loud.
        </p>
      )}
      <div className={cn("flex flex-wrap gap-2", !small && "sm:flex-nowrap")}>
        {buttons.map(({ key, href, storage, icon: Icon, label, name }) => (
          <Link
            key={key}
            href={href}
            aria-label={name}
            onClick={() => carry(storage)}
            className={cn(
              "inline-flex items-center justify-center gap-2 rounded-full font-bold transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2",
              small
                ? "min-h-11 bg-primary/10 px-5 text-sm text-secondary hover:bg-primary/20"
                : "min-h-12 w-full flex-1 whitespace-nowrap bg-foreground px-5 text-base text-background hover:bg-foreground/90",
            )}
          >
            <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
            {label}
          </Link>
        ))}
      </div>
      {quietCall && (
        <p className="mt-1 text-center">
          <Link
            href={call.href}
            aria-label={call.name}
            onClick={() => carry(call.storage)}
            className="inline-flex min-h-11 items-center px-3 text-sm font-semibold text-muted-foreground hover:text-foreground hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          >
            or plan a call
          </Link>
        </p>
      )}
    </div>
  );
}
