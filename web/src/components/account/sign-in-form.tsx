"use client";

import * as React from "react";
import Link from "next/link";
import { useMutation } from "@tanstack/react-query";
import { Mail } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { parseError } from "@/lib/api";
import { requestSignIn } from "@/lib/api/auth";

/** The app's own sign-in page for a dev_link the server returned. */
export function devPath(devLink: string): string | null {
  try {
    const token = new URL(devLink).searchParams.get("token");
    return token ? `/sign-in?token=${encodeURIComponent(token)}` : null;
  } catch {
    return null;
  }
}

/**
 * SignInForm asks for an email address and sends a one-time sign-in link.
 * There is no password: the link is how you sign in on any device, and
 * asking for a new one is how you get back in.
 */
export function SignInForm({
  next,
  askName = false,
  submitLabel = "Email me a sign-in link",
}: {
  next?: string;
  askName?: boolean;
  submitLabel?: string;
}) {
  const [email, setEmail] = React.useState("");
  const [name, setName] = React.useState("");
  const mutation = useMutation({
    mutationFn: () =>
      requestSignIn({ email: email.trim(), name: name.trim() || undefined, next }),
  });

  if (mutation.isSuccess) {
    const devLink = mutation.data.dev_link ? devPath(mutation.data.dev_link) : null;
    return (
      <div className="space-y-2 text-sm" role="status">
        <p className="flex items-center gap-2 font-medium">
          <Mail className="h-4 w-4" aria-hidden="true" />
          Check your email
        </p>
        <p className="text-muted-foreground">
          We sent a sign-in link to {email.trim()}. It works once, for 15 minutes.
        </p>
        {devLink && (
          <p>
            <Link href={devLink} className="underline">
              Open the sign-in link (local development only)
            </Link>
          </p>
        )}
        <Button variant="link" size="sm" className="px-0" onClick={() => mutation.reset()}>
          Use a different email
        </Button>
      </div>
    );
  }

  return (
    <form
      className="space-y-3"
      onSubmit={(event) => {
        event.preventDefault();
        if (email.trim()) mutation.mutate();
      }}
    >
      {askName && (
        <div className="space-y-1">
          <Label htmlFor="sign-in-name">Your name (optional)</Label>
          <Input
            id="sign-in-name"
            autoComplete="name"
            maxLength={100}
            value={name}
            onChange={(event) => setName(event.target.value)}
          />
        </div>
      )}
      <div className="space-y-1">
        <Label htmlFor="sign-in-email">Email</Label>
        <Input
          id="sign-in-email"
          type="email"
          required
          autoComplete="email"
          maxLength={254}
          value={email}
          onChange={(event) => setEmail(event.target.value)}
        />
      </div>
      <Button type="submit" disabled={mutation.isPending || !email.trim()}>
        {submitLabel}
      </Button>
      {mutation.isError && (
        <p role="alert" className="text-sm text-status-error">
          {parseError(mutation.error).message}
        </p>
      )}
    </form>
  );
}
