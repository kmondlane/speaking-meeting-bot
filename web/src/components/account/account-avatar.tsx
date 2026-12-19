"use client";

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { UserRound } from "lucide-react";
import { getAccount } from "@/lib/api/auth";
import { cn } from "@/lib/utils";

function useWho(): string {
  const { data } = useQuery({ queryKey: ["account"], queryFn: getAccount });
  return (data?.signed_in && (data.name || data.email)) || "";
}

/** Your initial, or a person until you're signed in. */
function Face({ who, className }: { who: string; className?: string }) {
  return (
    <span
      aria-hidden="true"
      className={cn(
        "flex shrink-0 items-center justify-center rounded-full bg-primary/20 font-serif font-semibold text-secondary dark:text-foreground",
        className,
      )}
    >
      {who ? who.trim().charAt(0).toUpperCase() : <UserRound className="h-4 w-4" />}
    </span>
  );
}

/**
 * Your account on a phone, in the top corner of the pages in the bottom bar,
 * after the Stitch home hub. From tablet up it's at the foot of the side rail.
 */
export function AccountAvatar({ className }: { className?: string }) {
  const who = useWho();
  return (
    <Link
      href="/account"
      aria-label={who ? `Account: ${who}` : "Account"}
      className={cn(
        "flex h-11 w-11 shrink-0 rounded-full border-2 border-card shadow-sm transition-shadow hover:shadow-md focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 md:hidden",
        className,
      )}
    >
      <Face who={who} className="h-full w-full text-base" />
    </Link>
  );
}

/** Your account at the foot of the side rail: your initial, and your name when it's open. */
export function RailAccount({ isActive }: { isActive: boolean }) {
  const who = useWho();
  return (
    <Link
      href="/account"
      aria-label={who ? `Account: ${who}` : "Account"}
      aria-current={isActive ? "page" : undefined}
      data-tip={who ? `Account: ${who}` : "Account"}
      className={cn(
        "flex h-11 items-center gap-2.5 rounded-full px-1 text-sm font-semibold transition-colors hover:bg-muted",
        "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring",
        isActive && "bg-muted",
      )}
    >
      <Face who={who} className="h-9 w-9 text-sm" />
      <span className="hidden min-w-0 truncate pr-3 rail-open:block">{who || "Account"}</span>
    </Link>
  );
}
