"use client";

import { useQuery } from "@tanstack/react-query";
import { CallSetup } from "@/components/talk/setup/call-setup";
import { useCallStart } from "@/components/talk/setup/use-call-start";
import { getAccount } from "@/lib/api/auth";
import { getPreferences } from "@/lib/api/profile";

/** New > Call: one screen, then call prep (/talks/{id}). */
export default function NewCallPage() {
  const begin = useCallStart();
  const preferences = useQuery({
    queryKey: ["preferences"],
    queryFn: getPreferences,
    retry: false,
  });
  const account = useQuery({ queryKey: ["account"], queryFn: getAccount, retry: false });
  // isFetched, not isPending: a failed request is pending again while it is
  // retried (a phone back online), and the form would lose what you typed.
  const ready = begin.ready && preferences.isFetched && account.isFetched;

  return (
    <div className="page page-wide">
      <h1 className="font-serif text-4xl font-bold leading-tight">Set up a call</h1>
      <p className="mb-8 mt-2 text-muted-foreground">
        Say who it&apos;s with and where you&apos;ll meet. The rest is ready.
      </p>
      {begin.error && (
        <p
          role="alert"
          className="mb-6 rounded-3xl bg-destructive/10 px-5 py-4 text-sm text-destructive"
        >
          {begin.error} You can still set up a call here.
        </p>
      )}
      {ready ? (
        <CallSetup
          begin={begin}
          accountName={account.data?.name?.trim()}
          persona={preferences.data?.facilitator}
        />
      ) : (
        <p className="text-muted-foreground" role="status">
          Loading…
        </p>
      )}
    </div>
  );
}
