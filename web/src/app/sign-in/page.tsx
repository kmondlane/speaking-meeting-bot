"use client";

import * as React from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useQueryClient } from "@tanstack/react-query";
import { AlertCircle } from "lucide-react";
import { SignInForm } from "@/components/account";
import { Button } from "@/components/ui/button";
import { parseError } from "@/lib/api";
import { safeNext, verifySignIn } from "@/lib/api/auth";

/**
 * Sign in with an emailed link. Without ?token= this asks for an email
 * address; with it (the link from the email) it signs this browser in and
 * returns to where you were.
 */
export default function SignInPage() {
  return (
    <div className="min-h-screen bg-background flex items-center justify-center p-4">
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
  return (
    <>
      <div className="space-y-2">
        <h1 className="font-serif text-3xl font-semibold">Sign in to Diadi</h1>
        <p className="text-muted-foreground">
          We&apos;ll email you a link. Your talks, partners and check-ins then follow you to any
          device where you sign in. There&apos;s no password.
        </p>
      </div>
      <SignInForm next={next} askName />
    </>
  );
}

function Verify({ token }: { token: string }) {
  const router = useRouter();
  const queryClient = useQueryClient();
  const [error, setError] = React.useState<string | null>(null);
  const [changed, setChanged] = React.useState(false);
  const started = React.useRef(false);

  React.useEffect(() => {
    // A link works once, so verify it once even if the page renders twice.
    if (started.current) return;
    started.current = true;
    verifySignIn(token)
      .then((account) => {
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
        <p className="text-muted-foreground">Signing you in...</p>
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
