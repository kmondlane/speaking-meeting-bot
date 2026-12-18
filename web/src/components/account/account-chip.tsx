"use client";

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { UserRound } from "lucide-react";
import { getAccount } from "@/lib/api/auth";

/** Who's signed in, or an invitation to sign in so your talks follow you. */
export function AccountChip({ next = "/hub" }: { next?: string }) {
  const { data } = useQuery({ queryKey: ["account"], queryFn: getAccount });
  if (!data) return null;
  if (data.signed_in) {
    return (
      <Link href="/account" className="inline-flex min-h-11 items-center gap-1 text-sm text-muted-foreground hover:underline">
        <UserRound className="h-4 w-4" aria-hidden="true" />
        {data.name || data.email}
      </Link>
    );
  }
  if (!data.sign_in_available) return null;
  return (
    <Link
      href={`/sign-in?next=${encodeURIComponent(next)}`}
      className="inline-flex min-h-11 items-center gap-1 text-sm text-muted-foreground hover:underline"
    >
      <UserRound className="h-4 w-4" aria-hidden="true" />
      Sign in to keep your calls on any device
    </Link>
  );
}
