"use client";

import Link from "next/link";
import { useMutation } from "@tanstack/react-query";
import { Mail } from "lucide-react";
import { Button } from "@/components/ui/button";
import { parseError } from "@/lib/api";
import { emailMeALink } from "@/lib/api/devices";
import { devPath } from "./sign-in-form";

/** Before a step that needs an emailed link opened just now: send it. The link
 * leads back to Settings. */
export function ConfirmItsYou({ email }: { email: string }) {
  const send = useMutation({ mutationFn: emailMeALink, retry: false });

  if (send.isSuccess) {
    const devLink = send.data.dev_link ? devPath(send.data.dev_link) : null;
    return (
      <div className="space-y-2 text-sm" role="status">
        <p className="flex items-center gap-2 font-medium">
          <Mail className="h-4 w-4" aria-hidden="true" />
          Check your email
        </p>
        {devLink && (
          <p>
            <Link href={devLink} className="underline">
              Open the sign-in link (local development only)
            </Link>
          </p>
        )}
      </div>
    );
  }
  return (
    <div className="space-y-2 text-sm">
      <p className="break-words">First, open a link we email to {email}.</p>
      <Button variant="outline" size="sm" disabled={send.isPending} onClick={() => send.mutate()}>
        Email me a link
      </Button>
      {send.isError && (
        <p role="alert" className="text-status-error">
          {parseError(send.error).message}
        </p>
      )}
    </div>
  );
}
