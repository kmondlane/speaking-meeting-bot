"use client";

import * as React from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertCircle } from "lucide-react";
import { SignInForm } from "@/components/account";
import { Button } from "@/components/ui/button";
import { parseError } from "@/lib/api";
import { getAccount, previewSignInLink, safeNext, verifySignIn } from "@/lib/api/auth";
import type { LinkPreviewResponse } from "@/lib/api/types";
import { setGoesWithoutAccount } from "@/lib/signed-out";

/**
 * Sign in with an emailed link. Without ?token= this asks for an email
 * address; with it (the link from the email) it signs this browser in and
 * returns to where you were.
 */
export default function SignInPage() {
  return (
    <div className="min-h-screen bg-background flex items-center justify-center p-6">
      <div className="w-full max-w-sm space-y-6">
        <React.Suspense fallback={null}>
          <SignIn />
        </React.Suspense>
      </div>
    </div>
  );
}

function SignIn() {
  const params = useSearchParams();
  const token = params.get("token");
  const next = safeNext(params.get("next")) ?? undefined;

  if (token) return <Verify token={token} />;
  return <Ask next={next} />;
}

function Ask({ next }: { next?: string }) {
  const router = useRouter();
  // The link may be opened in another tab: this one goes on too.
  const { data } = useQuery({
    queryKey: ["account"],
    queryFn: getAccount,
    refetchOnWindowFocus: "always",
  });
  const signedIn = data?.signed_in ?? false;
  React.useEffect(() => {
    if (signedIn) router.replace(next ?? "/hub");
  }, [signedIn, next, router]);

  return (
    <>
      <div className="space-y-2">
        <h1 className="font-serif text-3xl font-semibold">Sign in to Diadi</h1>
        <p className="text-muted-foreground">
          We&apos;ll email you a link. There&apos;s no password.
        </p>
      </div>
      <SignInForm next={next} askName />
      <Link
        href={next ?? "/hub"}
        onClick={() => setGoesWithoutAccount(true)}
        className="inline-flex min-h-11 items-center text-sm text-muted-foreground underline underline-offset-4"
      >
        Continue without an account
      </Link>
    </>
  );
}

function Verify({ token }: { token: string }) {
  const router = useRouter();
  const queryClient = useQueryClient();
  const [error, setError] = React.useState<string | null>(null);
  const [changed, setChanged] = React.useState(false);
  const [preview, setPreview] = React.useState<LinkPreviewResponse | null>(null);
  const [confirming, setConfirming] = React.useState(false);
  const started = React.useRef(false);
  const used = React.useRef(false);

  const applyLink = React.useCallback(() => {
    // A link works once, so use it once even if the page renders twice.
    if (used.current) return;
    used.current = true;
    setConfirming(true);
    verifySignIn(token)
      .then((account) => {
        // Known at once, so the next page doesn't ask to sign in again.
        queryClient.setQueryData(["account"], account);
        queryClient.invalidateQueries();
        if (account.email_changed) {
          if (account.signed_in) router.replace("/account?email=changed");
          else setChanged(true);
          return;
        }
        router.replace(safeNext(account.next) ?? "/hub");
      })
      .catch((err) => setError(parseError(err).message));
  }, [token, router, queryClient]);

  React.useEffect(() => {
    if (started.current) return;
    started.current = true;
    // Look before using the link. In the browser that asked for it, go
    // straight on. Anywhere else, ask first: someone could have sent you a
    // link to their own account.
    previewSignInLink(token)
      .then((found) => {
        if (found.same_browser) applyLink();
        else setPreview(found);
      })
      .catch((err) => setError(parseError(err).message));
  }, [token, applyLink]);

  if (preview && !confirming && !error) {
    const emailChange = preview.kind === "email_change";
    return (
      <div className="space-y-4">
        <h1 className="font-serif text-2xl font-semibold">
          {emailChange ? "Confirm your new email?" : "Sign in to Diadi?"}
        </h1>
        <p className="text-muted-foreground">
          {emailChange ? "This link moves your account to " : "This link signs this browser in as "}
          <strong className="text-foreground break-all">{preview.email}</strong>.
        </p>
        <p className="text-sm text-muted-foreground">
          The link was requested in a different browser. Continue only if you asked for it
          yourself. Calls you started in this browser won&apos;t move to that account.
        </p>
        <div className="flex gap-2">
          <Button onClick={applyLink}>{emailChange ? "Confirm new email" : "Sign in"}</Button>
          <Button asChild variant="outline">
            <Link href="/hub">Not me</Link>
          </Button>
        </div>
      </div>
    );
  }

  if (changed) {
    return (
      <div className="text-center space-y-4" role="status">
        <h1 className="font-serif text-2xl font-semibold">Your email is changed</h1>
        <p className="text-muted-foreground">
          From now on, sign in to Diadi with your new address.
        </p>
        <Button asChild variant="outline">
          <Link href="/sign-in">Sign in</Link>
        </Button>
      </div>
    );
  }
  if (!error) {
    return (
      <div className="text-center space-y-4" role="status">
        <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-primary mx-auto" />
        <p className="text-muted-foreground">{preview || confirming ? "Signing you in..." : "Checking your link..."}</p>
      </div>
    );
  }
  return (
    <div className="text-center space-y-4">
      <div className="mx-auto w-12 h-12 rounded-full bg-destructive/10 flex items-center justify-center">
        <AlertCircle className="h-6 w-6 text-destructive" aria-hidden="true" />
      </div>
      <h1 className="font-serif text-2xl font-semibold">That link didn&apos;t work</h1>
      <p className="text-muted-foreground">{error}</p>
      <Button asChild variant="outline">
        <Link href="/sign-in">Get a new link</Link>
      </Button>
    </div>
  );
}
