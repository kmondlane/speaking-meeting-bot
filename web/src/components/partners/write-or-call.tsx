"use client";

import * as React from "react";
import Link from "next/link";
import { PenLine, Phone } from "lucide-react";
import { cn } from "@/lib/utils";
import type { PartnerSummary, StepWay } from "@/lib/api/types";
import { GOAL_DRAFT_KEY } from "@/components/partners/analysis";
import { firstNameOf, WRITE_ABOUT_KEY, writePath } from "@/components/write/suggestions";

/**
 * The two ways to act on something with someone: write to them, or plan a
 * call. They are offered alike, side by side and the same size. When Diadi's
 * read says which one suits, that one comes first and says why it does.
 *
 * What it's about goes along in this tab's storage, never in the address: it
 * can come from your chat.
 */
export function WriteOrCall({
  partner,
  about,
  way,
  small = false,
  className,
}: {
  partner: Pick<PartnerSummary, "id" | "name">;
  about?: string | null;
  way?: StepWay | null;
  /** On a list of people, where the cards are small. */
  small?: boolean;
  className?: string;
}) {
  const first = firstNameOf(partner.name);
  const ways = [
    {
      key: "message" as const,
      href: writePath(partner.id),
      storage: WRITE_ABOUT_KEY(partner.id),
      icon: PenLine,
      label: small ? "Write" : `Write to ${first}`,
      name: `Write to ${first}`,
    },
    {
      key: "call" as const,
      href: `/talks/new?partner=${encodeURIComponent(partner.id)}`,
      storage: GOAL_DRAFT_KEY(partner.id),
      icon: Phone,
      label: small ? "Call" : "Plan a call",
      name: `Plan a call with ${first}`,
    },
  ];
  if (way === "call") ways.reverse();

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
      {way && (
        <p className="mb-2 text-sm text-muted-foreground" data-testid="step-way">
          {way === "message" ? "A message is enough for this one." : "This one goes better out loud."}
        </p>
      )}
      <div className={cn("flex flex-wrap gap-2", !small && "sm:flex-nowrap")}>
        {ways.map(({ key, href, storage, icon: Icon, label, name }) => (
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
    </div>
  );
}
