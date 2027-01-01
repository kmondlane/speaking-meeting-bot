"use client";

import * as React from "react";
import { usePathname, useRouter } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { getAccount } from "@/lib/api/auth";
import {
  SIGNED_OUT_EVENT,
  goesWithoutAccount,
  setGoesWithoutAccount,
  signInHere,
} from "@/lib/signed-out";

/**
 * Someone who isn't signed in is asked to, and comes back to the same page.
 * Left alone: a browser that has calls or people of its own, one that chose to
 * go on without an account, a server that can't send links, and Settings,
 * which has its own way to sign in.
 */
export function SignInGate({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const pathname = usePathname();
  const { data } = useQuery({
    queryKey: ["account"],
    queryFn: getAccount,
    refetchOnWindowFocus: true,
  });
  const signedIn = data?.signed_in ?? false;
  const asked =
    !!data &&
    !signedIn &&
    data.sign_in_available &&
    !data.keeps_here &&
    pathname !== "/account" &&
    !goesWithoutAccount();

  React.useEffect(() => {
    if (signedIn) setGoesWithoutAccount(false);
  }, [signedIn]);

  React.useEffect(() => {
    if (asked) router.replace(signInHere());
  }, [asked, router]);

  React.useEffect(() => {
    // Signed out from another device, or too long ago: a full load, so nothing
    // the account could see stays in this tab.
    const leave = () => window.location.replace(signInHere());
    window.addEventListener(SIGNED_OUT_EVENT, leave);
    return () => window.removeEventListener(SIGNED_OUT_EVENT, leave);
  }, []);

  return asked ? null : <>{children}</>;
}
