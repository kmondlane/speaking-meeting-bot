"use client";

import * as React from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Bell, BellOff, CheckCircle2, Circle, MessageCircle, MessageSquare } from "lucide-react";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { UnheardLabel } from "@/components/recap/summary-note";
import { Textarea } from "@/components/ui/textarea";
import {
  addFollowUp,
  listFollowUps,
  markFollowUpsSeen,
  parseError,
  postFollowUp,
  removeSummaryItem,
  setNoteEmails,
} from "@/lib/api";
import type { FollowUp, FollowUpMessage, FollowUpPostRequest } from "@/lib/api/types";
import type { ParticipantRole } from "@/types/talk";

const MAX_NOTE = 500;

const STATUS_TEXT: Record<FollowUp["status"], string> = {
  open: "Open",
  done: "Done",
  needs_change: "Needs a change",
};

function who(role: ParticipantRole, viewer: ParticipantRole, partnerName: string): string {
  return role === viewer ? "You" : partnerName;
}

function messageText(message: FollowUpMessage): string {
  const parts: string[] = [];
  if (message.status === "done") parts.push("marked it done");
  if (message.status === "needs_change") parts.push("asked to adjust it");
  if (message.status === "open") parts.push("reopened it");
  const action = parts.join(", ");
  if (message.text) return action ? `${action}: "${message.text}"` : `"${message.text}"`;
  return action;
}

/**
 * The pair's WhatsApp chat, as a thread both see: messages written in the
 * WhatsApp group arrive here, and what either person writes here goes to the
 * group. It takes notes only, no status.
 */
function WhatsAppThread({
  item,
  talkId,
  inviteToken,
  partnerName,
}: {
  item: FollowUp;
  talkId: string;
  inviteToken?: string;
  partnerName: string;
}) {
  const queryClient = useQueryClient();
  const viewer: ParticipantRole = inviteToken ? "invitee" : "creator";
  const [note, setNote] = React.useState("");
  const mutation = useMutation({
    mutationFn: (text: string) => postFollowUp(talkId, item.id, { text, invite_token: inviteToken }),
    onSuccess: () => {
      setNote("");
      queryClient.invalidateQueries({ queryKey: ["follow-ups", talkId] });
    },
  });

  return (
    <li className="rounded-card border p-4 space-y-3" aria-label="WhatsApp chat">
      <div className="flex items-start gap-3">
        <MessageCircle className="mt-0.5 h-5 w-5 shrink-0 text-primary" aria-hidden="true" />
        <div className="min-w-0 flex-1">
          <p className="font-medium">{item.title}</p>
          <p className="text-sm text-muted-foreground">
            Messages from your WhatsApp chat with {partnerName}. What you write here goes to the chat too.
          </p>
        </div>
      </div>

      {item.messages.length > 0 && (
        <ul className="space-y-1 border-l pl-4 text-sm">
          {item.messages.map((message, index) => (
            <li key={index} className="break-words">
              <span className="font-medium">{who(message.role, viewer, partnerName)}</span>{" "}
              {message.text}
              {message.via === "whatsapp" && (
                <span className="ml-2 text-xs uppercase tracking-wide text-muted-foreground">via WhatsApp</span>
              )}
            </li>
          ))}
        </ul>
      )}

      <form
        className="space-y-2"
        onSubmit={(event) => {
          event.preventDefault();
          if (note.trim()) mutation.mutate(note.trim());
        }}
      >
        <Textarea
          aria-label="Write in the WhatsApp chat"
          value={note}
          maxLength={MAX_NOTE}
          onChange={(event) => setNote(event.target.value)}
          className="min-h-[64px]"
          placeholder={`A message for ${partnerName}`}
        />
        <div className="flex items-center justify-between gap-3">
          <p className="text-xs text-muted-foreground">
            {note.length}/{MAX_NOTE}
          </p>
          <Button size="sm" type="submit" disabled={!note.trim() || mutation.isPending}>
            Send
          </Button>
        </div>
      </form>

      {mutation.isError && (
        <p role="alert" className="text-sm text-status-error">
          {parseError(mutation.error).message}
        </p>
      )}
    </li>
  );
}

function FollowUpItem({
  item,
  talkId,
  inviteToken,
  partnerName,
}: {
  item: FollowUp;
  talkId: string;
  inviteToken?: string;
  partnerName: string;
}) {
  const queryClient = useQueryClient();
  const viewer: ParticipantRole = inviteToken ? "invitee" : "creator";
  const [note, setNote] = React.useState("");
  const [writing, setWriting] = React.useState(false);
  const [confirming, setConfirming] = React.useState(false);
  const mutation = useMutation({
    mutationFn: (data: Omit<FollowUpPostRequest, "invite_token">) =>
      postFollowUp(talkId, item.id, { ...data, invite_token: inviteToken }),
    onSuccess: () => {
      setNote("");
      setWriting(false);
      queryClient.invalidateQueries({ queryKey: ["follow-ups", talkId] });
      queryClient.invalidateQueries({ queryKey: ["partners"] });
    },
  });
  const done = item.status === "done";
  const removal = useMutation({
    mutationFn: () => removeSummaryItem(talkId, item.id, inviteToken),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["follow-ups", talkId] });
      queryClient.invalidateQueries({ queryKey: ["talk-summary", talkId] });
      queryClient.invalidateQueries({ queryKey: ["partners"] });
    },
  });
  const failed = mutation.error ?? removal.error;

  return (
    <li className="rounded-card border p-4 space-y-3">
      <div className="flex items-start gap-3">
        {done ? (
          <CheckCircle2 className="mt-0.5 h-5 w-5 shrink-0 text-status-active" aria-hidden="true" />
        ) : (
          <Circle className="mt-0.5 h-5 w-5 shrink-0 text-muted-foreground" aria-hidden="true" />
        )}
        <div className="min-w-0 flex-1">
          <p className={cn("font-medium", done && "text-muted-foreground line-through")}>{item.title}</p>
          {item.detail && <p className="text-sm text-muted-foreground">{item.detail}</p>}
          <p className="mt-1 text-xs text-muted-foreground">
            {item.kind === "agreement" ? "Agreement" : "Action item"}
            {item.added_by && ` · added by ${item.added_by === viewer ? "you" : partnerName}`} ·{" "}
            {STATUS_TEXT[item.status]}
          </p>
          {item.unheard && <UnheardLabel className="mt-1" />}
        </div>
      </div>

      {item.messages.length > 0 && (
        <ul className="space-y-1 border-l pl-4 text-sm">
          {item.messages.map((message, index) => (
            <li key={index}>
              <span className="font-medium">{who(message.role, viewer, partnerName)}</span>{" "}
              {messageText(message)}
            </li>
          ))}
        </ul>
      )}

      <div className="flex flex-wrap gap-2">
        {!done && (
          <Button size="sm" disabled={mutation.isPending} onClick={() => mutation.mutate({ status: "done" })}>
            Mark done
          </Button>
        )}
        {done && (
          <Button
            size="sm"
            variant="outline"
            disabled={mutation.isPending}
            onClick={() => mutation.mutate({ status: "open" })}
          >
            Reopen
          </Button>
        )}
        {!done && (
          <Button
            size="sm"
            variant="outline"
            disabled={mutation.isPending}
            onClick={() => mutation.mutate({ text: "Running late on this" })}
          >
            Running late
          </Button>
        )}
        {!done && item.status !== "needs_change" && (
          <Button
            size="sm"
            variant="outline"
            disabled={mutation.isPending}
            onClick={() => mutation.mutate({ status: "needs_change", text: "Can we adjust this?" })}
          >
            Can we adjust this?
          </Button>
        )}
        <Button size="sm" variant="ghost" onClick={() => setWriting((current) => !current)}>
          <MessageSquare className="mr-1 h-4 w-4" aria-hidden="true" />
          Add a note
        </Button>
        {/* What the summary listed can be wrong; either of you can take it out. */}
        {!item.added_by && (
          <Button
            size="sm"
            variant="ghost"
            disabled={removal.isPending}
            onClick={() =>
              // Notes and a done mark go with it, for both, so ask first.
              item.messages.length > 0 || item.status !== "open" ? setConfirming(true) : removal.mutate()
            }
          >
            Not right? Remove it
          </Button>
        )}
      </div>

      {confirming && (
        <div className="space-y-2 rounded-card border p-4 text-sm">
          <p>
            Removing this also removes its notes and done mark, for you and {partnerName}. You can&apos;t undo
            it.
          </p>
          <div className="flex gap-2">
            <Button size="sm" variant="destructive" disabled={removal.isPending} onClick={() => removal.mutate()}>
              Remove for both
            </Button>
            <Button size="sm" variant="outline" onClick={() => setConfirming(false)}>
              Keep it
            </Button>
          </div>
        </div>
      )}

      {writing && (
        <form
          className="space-y-2"
          onSubmit={(event) => {
            event.preventDefault();
            if (note.trim()) mutation.mutate({ text: note.trim() });
          }}
        >
          <Textarea
            aria-label={`Note on ${item.title}`}
            value={note}
            maxLength={MAX_NOTE}
            onChange={(event) => setNote(event.target.value)}
            className="min-h-[80px]"
            placeholder="A quick update for both of you"
          />
          <div className="flex items-center justify-between gap-3">
            <p className="text-xs text-muted-foreground">
              {note.length}/{MAX_NOTE}. Working through a disagreement? That goes better in a call than in
              notes.
            </p>
            <Button size="sm" type="submit" disabled={!note.trim() || mutation.isPending}>
              Send
            </Button>
          </div>
        </form>
      )}

      {failed && (
        <p role="alert" className="text-sm text-status-error">
          {parseError(failed).message}
        </p>
      )}
    </li>
  );
}

function AddAgreement({
  talkId,
  inviteToken,
}: {
  talkId: string;
  inviteToken?: string;
}) {
  const queryClient = useQueryClient();
  const [title, setTitle] = React.useState("");
  const mutation = useMutation({
    mutationFn: (next: string) => addFollowUp(talkId, next, inviteToken),
    onSuccess: () => {
      setTitle("");
      queryClient.invalidateQueries({ queryKey: ["follow-ups", talkId] });
      queryClient.invalidateQueries({ queryKey: ["partners"] });
    },
  });
  return (
    <form
      className="space-y-2"
      onSubmit={(event) => {
        event.preventDefault();
        if (title.trim() && !mutation.isPending) mutation.mutate(title.trim());
      }}
    >
      <div className="flex gap-2">
        <Input
          aria-label="Something you agreed"
          placeholder="Something you agreed"
          maxLength={200}
          value={title}
          onChange={(event) => setTitle(event.target.value)}
        />
        <Button size="sm" type="submit" disabled={!title.trim() || mutation.isPending}>
          Add agreement
        </Button>
      </div>
      {mutation.isError && (
        <p role="alert" className="text-sm text-status-error">
          {parseError(mutation.error).message}
        </p>
      )}
    </form>
  );
}

function NoteEmails({
  talkId,
  inviteToken,
  partnerName,
  enabled,
}: {
  talkId: string;
  inviteToken?: string;
  partnerName: string;
  enabled: boolean;
}) {
  const queryClient = useQueryClient();
  const [email, setEmail] = React.useState("");
  const [open, setOpen] = React.useState(false);
  const mutation = useMutation({
    mutationFn: (next?: string) => setNoteEmails(talkId, { invite_token: inviteToken, email: next }),
    onSuccess: () => {
      setEmail("");
      setOpen(false);
      queryClient.invalidateQueries({ queryKey: ["follow-ups", talkId] });
    },
  });

  if (enabled) {
    return (
      <div className="flex flex-wrap items-center justify-between gap-2 text-sm text-muted-foreground">
        <span className="flex items-center gap-1">
          <Bell className="h-4 w-4" aria-hidden="true" />
          We&apos;ll email you when {partnerName} adds a note.
        </span>
        <Button size="sm" variant="ghost" disabled={mutation.isPending} onClick={() => mutation.mutate(undefined)}>
          <BellOff className="mr-1 h-4 w-4" aria-hidden="true" />
          Stop emails
        </Button>
      </div>
    );
  }
  if (!open) {
    return (
      <Button
        size="sm"
        variant="ghost"
        className="h-auto min-h-11 max-w-full whitespace-normal py-2 text-left md:min-h-9"
        onClick={() => setOpen(true)}
      >
        <Bell className="mr-1 h-4 w-4" aria-hidden="true" />
        Email me when {partnerName} adds a note
      </Button>
    );
  }
  return (
    <form
      className="space-y-2"
      onSubmit={(event) => {
        event.preventDefault();
        if (email.trim()) mutation.mutate(email.trim());
      }}
    >
      <div className="flex gap-2">
        <Input
          type="email"
          aria-label="Your email"
          placeholder="you@example.com"
          value={email}
          onChange={(event) => setEmail(event.target.value)}
        />
        <Button size="sm" type="submit" disabled={!email.trim() || mutation.isPending}>
          Turn on
        </Button>
      </div>
      <p className="text-xs text-muted-foreground">
        The email only says there&apos;s a new note and links here. {partnerName} never sees your address.
      </p>
      {mutation.isError && (
        <p role="alert" className="text-sm text-status-error">
          {parseError(mutation.error).message}
        </p>
      )}
    </form>
  );
}

interface FollowUpsProps {
  talkId: string;
  partnerName: string;
  /** Set when the invited partner views this from their invite link. */
  inviteToken?: string;
  className?: string;
}

/**
 * FollowUps lists what the pair agreed in a talk, so both people can follow
 * through between talks. Both see the same items and the same notes.
 */
export function FollowUps({ talkId, partnerName, inviteToken, className }: FollowUpsProps) {
  const queryClient = useQueryClient();
  const { data, error } = useQuery({
    queryKey: ["follow-ups", talkId, inviteToken ?? "creator"],
    queryFn: () => listFollowUps(talkId, inviteToken),
  });
  // Notes that were new when this opened stay marked as new while it's open;
  // the server is told they've been read.
  const [newOnOpen, setNewOnOpen] = React.useState(0);
  const unread = data?.unread ?? 0;
  React.useEffect(() => {
    if (unread > 0) {
      setNewOnOpen(unread);
      markFollowUpsSeen(talkId, inviteToken)
        .then(() => queryClient.invalidateQueries({ queryKey: ["partners"] }))
        .catch(() => undefined);
    }
  }, [unread, talkId, inviteToken, queryClient]);

  return (
    <Card className={className}>
      <CardHeader>
        <CardTitle className="font-serif text-xl">
          Follow-ups
          {newOnOpen > 0 && (
            <span className="ml-2 rounded-full bg-primary px-2 py-0.5 align-middle font-sans text-xs text-primary-foreground">
              {newOnOpen} new {newOnOpen === 1 ? "note" : "notes"}
            </span>
          )}
        </CardTitle>
        <CardDescription>
          {data?.follow_ups.some((item) => item.unheard)
            ? "What's listed for this call."
            : "What you agreed in this call."}{" "}
          You and {partnerName} see the same list and each other&apos;s notes.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-3">
        {error && (
          <p role="alert" className="text-sm text-status-error">
            {parseError(error).message}
          </p>
        )}
        {/* Not ready: no summary came from what was said. */}
        {data && !data.follow_ups.some((item) => item.kind !== "whatsapp") && (
          <p className="text-sm text-muted-foreground">
            {data.ready
              ? `There's nothing on the list for this call. Write down what you agreed, and you and ${partnerName} will both see it.`
              : `${
                  data.words_kept
                    ? "Diadi hasn't made a list of agreements from this call."
                    : "Diadi didn't keep what was said, so it has no list of agreements."
                } Write down what you agreed, and you and ${partnerName} will both see it.`}
          </p>
        )}
        {data && data.follow_ups.length > 0 && (
          <ul className="space-y-3">
            {data.follow_ups.map((item) =>
              item.kind === "whatsapp" ? (
                <WhatsAppThread
                  key={item.id}
                  item={item}
                  talkId={talkId}
                  inviteToken={inviteToken}
                  partnerName={partnerName}
                />
              ) : (
                <FollowUpItem
                  key={item.id}
                  item={item}
                  talkId={talkId}
                  inviteToken={inviteToken}
                  partnerName={partnerName}
                />
              ),
            )}
          </ul>
        )}
        {data && <AddAgreement talkId={talkId} inviteToken={inviteToken} />}
        {data && data.follow_ups.length > 0 && data.email_available && (
          <NoteEmails
            talkId={talkId}
            inviteToken={inviteToken}
            partnerName={partnerName}
            enabled={data.email_notices}
          />
        )}
      </CardContent>
    </Card>
  );
}
