"use client";

import * as React from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, CheckCircle2, Clock, MessageCircle } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { getWhatsApp, joinWhatsApp, leaveWhatsApp, parseError } from "@/lib/api";
import { cn } from "@/lib/utils";
import type { WhatsAppStatus } from "@/lib/api/types";

interface WhatsAppChatProps {
  talkId: string;
  /** Set when the invited partner views this from their invite link. */
  inviteToken?: string;
  className?: string;
}

function stateLine(data: WhatsAppStatus): { text: string; done: boolean } | null {
  const other = data.other.name;
  switch (data.state) {
    case "confirm":
      return { text: "Waiting for your message on WhatsApp", done: false };
    case "waiting":
      return { text: `Waiting for ${other} to join`, done: false };
    case "chat_created":
      return { text: "Chat created on WhatsApp", done: true };
    case "busy":
      return {
        text: "Diadi has started as many WhatsApp chats as it can today. Yours starts soon; check back later.",
        done: false,
      };
    case "trouble":
      return { text: "Diadi couldn't reach WhatsApp just now. Check back in a while.", done: false };
    default:
      return null;
  }
}

/**
 * WhatsAppChat is the opt-in for messages between talks on WhatsApp. Each
 * person joins with their own number and an explicit tick, and sends Diadi a
 * message from it to show it's theirs; once both have, Diadi makes a WhatsApp
 * chat for the two of them. Hidden when this Diadi doesn't sync with WhatsApp
 * for this call.
 */
export function WhatsAppChat({ talkId, inviteToken, className }: WhatsAppChatProps) {
  const queryClient = useQueryClient();
  const queryKey = ["whatsapp", talkId, inviteToken ?? "mine"];
  const { data } = useQuery({
    queryKey,
    queryFn: () => getWhatsApp(talkId, inviteToken),
    retry: false,
    // The confirmation arrives on WhatsApp, not here: look for it.
    refetchInterval: (query) => (query.state.data?.proof ? 4000 : false),
  });
  const [phone, setPhone] = React.useState("");
  const [consent, setConsent] = React.useState(false);

  const settle = (next: WhatsAppStatus) => {
    queryClient.setQueryData(queryKey, next);
    queryClient.invalidateQueries({ queryKey: ["whatsapp", talkId] });
    queryClient.invalidateQueries({ queryKey: ["follow-ups", talkId] });
  };
  const join = useMutation({
    mutationFn: () => joinWhatsApp(talkId, { phone: phone.trim(), consent, invite_token: inviteToken }),
    onSuccess: (next) => {
      setPhone("");
      setConsent(false);
      settle(next);
    },
  });
  const leave = useMutation({
    mutationFn: () => leaveWhatsApp(talkId, inviteToken),
    onSuccess: settle,
  });

  if (!data || !data.enabled) return null;

  const other = data.other.name;
  const line = stateLine(data);
  const numberId = `whatsapp-number-${talkId}`;
  const consentId = `whatsapp-consent-${talkId}`;
  const error = join.error ?? leave.error;

  return (
    <Card className={className}>
      <CardHeader>
        <p className="section-header">Between calls</p>
        <CardTitle className="flex items-center gap-2 text-xl">
          <MessageCircle className="h-5 w-5 text-primary" aria-hidden="true" />
          WhatsApp chat
        </CardTitle>
        <CardDescription>
          A WhatsApp chat for you and {other}. Notes, things marked done, requests for a next call and
          summaries show up there, and what you write there shows up here for both of you.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        {line && (
          <p role="status" className="flex items-start gap-2 text-sm font-medium">
            {line.done ? (
              <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-status-active" aria-hidden="true" />
            ) : (
              <Clock className="mt-0.5 h-4 w-4 shrink-0 text-muted-foreground" aria-hidden="true" />
            )}
            <span>{line.text}</span>
          </p>
        )}
        {data.state === "chat_created" && data.you.invite_sent && (
          <p className="text-sm">
            Couldn&apos;t add you; we sent you an invite link on WhatsApp. Open it to join the chat.
          </p>
        )}
        {data.state === "chat_created" && data.other.invite_sent && (
          <p className="text-sm text-muted-foreground">
            WhatsApp didn&apos;t let Diadi add {other}, so Diadi sent them an invite link.
          </p>
        )}

        {data.proof && (
          <div className="space-y-3 rounded-card border p-3 text-sm">
            <p>
              Show us the number is yours: send this message from it to Diadi&apos;s WhatsApp,{" "}
              <span className="whitespace-nowrap">{data.proof.number}</span>. The chat is made with the number
              it comes from. The code works for an hour.
            </p>
            <p data-testid="whatsapp-proof" className="select-all break-words rounded-sm bg-muted p-2">
              {data.proof.text}
            </p>
            <Button asChild>
              <a href={data.proof.link} target="_blank" rel="noopener noreferrer">
                Open WhatsApp to send it
              </a>
            </Button>
          </div>
        )}

        {data.you.opted_in ? (
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-card border p-3 text-sm">
            <span>
              Your number{data.you.number_ending ? ` ending in ${data.you.number_ending}` : ""}
            </span>
            <Button
              size="sm"
              variant="outline"
              disabled={leave.isPending}
              onClick={() => leave.mutate()}
            >
              Stop syncing
            </Button>
          </div>
        ) : !data.can_join ? (
          <p className="text-sm text-muted-foreground">
            You can join a WhatsApp chat with {other} here once you&apos;ve accepted the invitation and{" "}
            {other} has joined.
          </p>
        ) : (
          <form
            className="space-y-3"
            onSubmit={(event) => {
              event.preventDefault();
              if (phone.trim() && consent) join.mutate();
            }}
          >
            {data.other.opted_in && (
              <p className="text-sm">{other} has joined. Add your number to start the chat.</p>
            )}
            <div className="space-y-2">
              <Label htmlFor={numberId}>Your WhatsApp number</Label>
              <Input
                id={numberId}
                type="tel"
                inputMode="tel"
                autoComplete="tel"
                placeholder="+44 7700 900123"
                value={phone}
                maxLength={32}
                onChange={(event) => setPhone(event.target.value)}
              />
              <p className="text-xs text-muted-foreground">With your country code, starting with +.</p>
            </div>
            {/* The real checkbox is a 44x44 tap target laid, unseen, over the 20px box drawn beside it. */}
            <div className="relative flex items-start gap-3">
              <input
                id={consentId}
                type="checkbox"
                checked={consent}
                onChange={(event) => setConsent(event.target.checked)}
                className="peer absolute -left-3 -top-2.5 z-10 h-11 w-11 cursor-pointer opacity-0"
              />
              <span
                aria-hidden="true"
                className={cn(
                  "mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-sm border transition-colors peer-focus-visible:ring-2 peer-focus-visible:ring-ring peer-focus-visible:ring-offset-2",
                  consent ? "border-primary bg-primary text-primary-foreground" : "border-muted-foreground bg-background",
                )}
              >
                {consent && <Check className="h-3.5 w-3.5" strokeWidth={3} />}
              </span>
              <label htmlFor={consentId} className="cursor-pointer text-sm">
                Add me to a WhatsApp chat with {other} for messages between calls
              </label>
            </div>
            <Button
              type="submit"
              variant={data.proof ? "outline" : "default"}
              disabled={!phone.trim() || !consent || join.isPending}
            >
              {data.proof ? "Use another number" : "Join the WhatsApp chat"}
            </Button>
          </form>
        )}

        <p className="text-xs text-muted-foreground">
          Diadi uses your number only for this chat and never shows it to {other} here. It deletes your
          number when you stop syncing or the call is deleted. Messages in this shared chat aren&apos;t used
          for your status.
        </p>
        {error && (
          <p role="alert" className="text-sm text-status-error">
            {parseError(error).message}
          </p>
        )}
      </CardContent>
    </Card>
  );
}
