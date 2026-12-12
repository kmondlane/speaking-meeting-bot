"use client";

import * as React from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { CheckCircle2 } from "lucide-react";
import { ApiError } from "@/lib/api";
import { claimTalk, getAccount } from "@/lib/api/auth";
import { SignInForm } from "./sign-in-form";

/**
 * KeepOnAccount is the invited partner's way to find a talk again without
 * the invite link: signed in, the talk is kept on their account (and shows on
 * their Partners page on any device). Without an account the invite link
 * keeps working as before.
 */
export function KeepOnAccount({ talkId, inviteToken }: { talkId: string; inviteToken: string }) {
  const account = useQuery({ queryKey: ["account"], queryFn: getAccount });
  const claim = useMutation({ mutationFn: () => claimTalk(talkId, inviteToken) });
  const signedIn = account.data?.signed_in ?? false;
  const { mutate, isIdle } = claim;

  React.useEffect(() => {
    if (signedIn && isIdle) mutate();
  }, [signedIn, isIdle, mutate]);

  if (!account.data) return null;

  if (signedIn) {
    if (claim.isError) {
      const status = claim.error instanceof ApiError ? claim.error.status : 0;
      // 400: this is your own talk, nothing to keep.
      if (status === 400) return null;
      return (
        <p className="rounded-card border p-4 text-sm text-muted-foreground">
          {status === 409
            ? "Another account already keeps this talk. Your invite link still works."
            : "This talk couldn't be kept on your account just now. Your invite link still works."}
        </p>
      );
    }
    if (!claim.isSuccess) return null;
    return (
      <p className="flex items-center gap-2 rounded-card border p-4 text-sm">
        <CheckCircle2 className="h-4 w-4 text-status-active" aria-hidden="true" />
        Kept on your account ({account.data.email}). You&apos;ll find it under Partners on any device.
      </p>
    );
  }

  if (!account.data.sign_in_available) return null;
  return (
    <div className="space-y-3 rounded-card border p-4">
      <div>
        <h2 className="font-serif text-lg font-semibold">Keep this talk</h2>
        <p className="text-sm text-muted-foreground">
          Sign in with your email to find this talk, your notes and how you two are doing on any
          device, without this link.
        </p>
      </div>
      <SignInForm next={`/invite/${inviteToken}`} />
    </div>
  );
}
