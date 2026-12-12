"use client";

import * as React from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, Circle, MessageSquare, RefreshCw } from "lucide-react";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Textarea } from "@/components/ui/textarea";
import { listFollowUps, parseError, postFollowUp } from "@/lib/api";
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
            {item.kind === "agreement" ? "Agreement" : "Action item"} · {STATUS_TEXT[item.status]}
          </p>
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
      </div>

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
              {note.length}/{MAX_NOTE}. Working through a disagreement? That goes better in a talk than in
              notes.
            </p>
            <Button size="sm" type="submit" disabled={!note.trim() || mutation.isPending}>
              Send
            </Button>
          </div>
        </form>
      )}

      {mutation.isError && (
        <p role="alert" className="text-sm text-status-error">
          {parseError(mutation.error).message}
        </p>
      )}
    </li>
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
  const { data, error, refetch, isFetching } = useQuery({
    queryKey: ["follow-ups", talkId, inviteToken ?? "creator"],
    queryFn: () => listFollowUps(talkId, inviteToken),
  });

  return (
    <Card className={className}>
      <CardHeader>
        <CardTitle className="font-serif text-xl">Follow-ups</CardTitle>
        <CardDescription>
          What you agreed in this talk. You and {partnerName} see the same list and each other&apos;s notes.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-3">
        {error && (
          <p role="alert" className="text-sm text-status-error">
            {parseError(error).message}
          </p>
        )}
        {data && !data.ready && (
          <div className="flex items-center justify-between gap-3 text-sm text-muted-foreground">
            <span>Follow-ups appear once the talk summary is ready.</span>
            <Button size="sm" variant="ghost" disabled={isFetching} onClick={() => refetch()}>
              <RefreshCw className="mr-1 h-4 w-4" aria-hidden="true" />
              Check again
            </Button>
          </div>
        )}
        {data && data.ready && data.follow_ups.length === 0 && (
          <p className="text-sm text-muted-foreground">This talk didn&apos;t end with anything to follow up.</p>
        )}
        {data && data.follow_ups.length > 0 && (
          <ul className="space-y-3">
            {data.follow_ups.map((item) => (
              <FollowUpItem
                key={item.id}
                item={item}
                talkId={talkId}
                inviteToken={inviteToken}
                partnerName={partnerName}
              />
            ))}
          </ul>
        )}
      </CardContent>
    </Card>
  );
}
