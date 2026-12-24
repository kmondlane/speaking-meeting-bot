"use client";

import * as React from "react";
import { useQuery } from "@tanstack/react-query";
import { Check, Copy, ExternalLink, MessageCircle } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { getWriteContext } from "@/lib/api/write";
import { inviteLink, PLATFORM_NAMES } from "@/lib/call-links";
import type { Platform } from "@/types/talk";

const ACTION = "w-full whitespace-nowrap px-4 normal-case tracking-normal";

function LinkField({
  label,
  hint,
  url,
  also,
  quiet,
  children,
}: {
  label: string;
  hint: string;
  url: string;
  /** A line copied after the link. */
  also?: string;
  /** Copying isn't the main thing to do here. */
  quiet?: boolean;
  children?: React.ReactNode;
}) {
  const id = React.useId();
  const [state, setState] = React.useState<"idle" | "copied" | "failed">("idle");
  const field = React.useRef<HTMLInputElement>(null);

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(also ? `${url}\n${also}` : url);
      setState("copied");
      setTimeout(() => setState("idle"), 2000);
    } catch {
      // The browser won't let us: leave it selected, ready to copy by hand.
      field.current?.select();
      setState("failed");
    }
  };

  return (
    <div className="space-y-3">
      <div>
        <label htmlFor={id} className="font-serif text-lg font-semibold">
          {label}
        </label>
        <p id={`${id}-hint`} className="text-sm text-muted-foreground">
          {hint}
        </p>
      </div>
      <input
        ref={field}
        id={id}
        readOnly
        value={url}
        aria-describedby={`${id}-hint`}
        onFocus={(event) => event.target.select()}
        className="h-12 w-full text-ellipsis rounded-full bg-muted px-5 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
      />
      <div className="flex gap-2">
        <Button
          type="button"
          variant={children || quiet ? "outline" : "default"}
          onClick={copy}
          aria-label={`Copy the ${label.toLowerCase()}`}
          className={ACTION}
        >
          {state === "copied" ? <Check aria-hidden="true" /> : <Copy aria-hidden="true" />}
          {state === "copied" ? "Copied" : "Copy"}
        </Button>
        {children}
      </div>
      <p role="status" className={state === "failed" ? "text-sm text-destructive" : "sr-only"}>
        {state === "failed"
          ? `Your browser didn't allow copying. The link is selected, so copy it from there.${
              also ? ` Send this with it: ${also}` : ""
            }`
          : state === "copied"
            ? `${label} copied`
            : ""}
      </p>
    </div>
  );
}

/**
 * The invite in a short message of your own, opened in WhatsApp for you to
 * send. It holds their first name and the link, nothing from your chat.
 */
function SendInvite({
  partnerName,
  partnerId,
  url,
}: {
  partnerName: string;
  partnerId?: string;
  url: string;
}) {
  const id = React.useId();
  const first = partnerName.trim().split(/\s+/)[0];
  const [message, setMessage] = React.useState(
    `Hi ${first}, I've set up a call for us on Diadi: ${url}`,
  );
  // Their number, when you brought your WhatsApp chat in. Without it WhatsApp
  // asks who to send to.
  const { data } = useQuery({
    queryKey: ["write-context", partnerId],
    queryFn: () => getWriteContext(partnerId!),
    enabled: !!partnerId,
    retry: false,
  });
  const number = data?.whatsapp_number ?? "";
  return (
    <div className="space-y-3">
      <div>
        <label htmlFor={id} className="text-sm font-medium">
          Message to {first}
        </label>
        <p id={`${id}-hint`} className="text-sm text-muted-foreground">
          Change it if you like. It opens in WhatsApp, and you press send.
        </p>
      </div>
      <Textarea
        id={id}
        value={message}
        onChange={(event) => setMessage(event.target.value)}
        aria-describedby={`${id}-hint`}
        className="min-h-[88px]"
      />
      <Button asChild className={ACTION}>
        <a
          href={`https://wa.me/${number}?text=${encodeURIComponent(message)}`}
          target="_blank"
          rel="noopener noreferrer"
        >
          <MessageCircle aria-hidden="true" />
          Send on WhatsApp
        </a>
      </Button>
    </div>
  );
}

/**
 * The call's two links, named by what each is for: the invite is for the other
 * person to say yes, the meeting is where you both talk.
 */
export function CallLinks({
  partnerName,
  partnerId,
  partnerAccepted,
  inviteToken,
  meetingUrl,
  platform,
  linkLine,
}: {
  partnerName: string;
  /** Them among your people, for their WhatsApp number. */
  partnerId?: string;
  partnerAccepted: boolean;
  /** Left out for the invited person, who has nobody to invite. */
  inviteToken?: string;
  meetingUrl?: string;
  platform: Platform;
  /** What whoever gets the meeting link should know; copied with it. */
  linkLine?: string;
}) {
  const meeting = meetingUrl && /^https?:\/\//i.test(meetingUrl) ? meetingUrl : undefined;
  if (!inviteToken && !meeting) return null;
  return (
    <section
      aria-label="Links for this call"
      className="space-y-6 rounded-[2rem] bg-card p-6 shadow-card"
    >
      {inviteToken && (
        <LinkField
          quiet={!partnerAccepted}
          label="Invite link"
          hint={
            partnerAccepted
              ? `${partnerName} has accepted. This link is their way back to the call.`
              : `Send this to ${partnerName}. They open it to accept the call and agree to the recording.`
          }
          url={inviteLink(inviteToken)}
        />
      )}
      {inviteToken && !partnerAccepted && (
        <SendInvite partnerName={partnerName} partnerId={partnerId} url={inviteLink(inviteToken)} />
      )}
      {meeting && (
        <LinkField
          label="Meeting link"
          hint={`Where you both talk, on ${PLATFORM_NAMES[platform]}. ${
            inviteToken ? `${partnerName} finds it on their invite too.` : "Diadi joins you there."
          }${
            linkLine
              ? " Copying it adds a line about Diadi. Let Diadi in only when everyone there knows."
              : ""
          }`}
          url={meeting}
          also={linkLine}
        >
          <Button asChild variant="outline" className={ACTION}>
            <a href={meeting} target="_blank" rel="noopener noreferrer">
              <ExternalLink aria-hidden="true" />
              Open meeting
            </a>
          </Button>
        </LinkField>
      )}
    </section>
  );
}
