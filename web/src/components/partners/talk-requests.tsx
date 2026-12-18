"use client";

import * as React from "react";
import Link from "next/link";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CalendarClock } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { answerTalkRequest, askForTalk, listTalkRequests, parseError } from "@/lib/api";
import type { TalkRequest, TalkRequestAnswer } from "@/lib/api/types";
import type { ParticipantRole } from "@/types/talk";

const MAX_GOAL = 200;
const MAX_NOTE = 500;
const MAX_TIMES = 3;

/** A suggested time in the reader's own time zone. */
export function formatRequestTime(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return date.toLocaleString([], {
    weekday: "short",
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  });
}

const STATUS_TEXT: Record<TalkRequest["status"], string> = {
  open: "Waiting for an answer",
  accepted: "Accepted",
  declined: "Declined",
  withdrawn: "Withdrawn",
  scheduled: "Call set up",
};

function RequestItem({
  item,
  talkId,
  viewer,
  partnerName,
  inviteToken,
}: {
  item: TalkRequest;
  talkId: string;
  viewer: ParticipantRole;
  partnerName: string;
  inviteToken?: string;
}) {
  const queryClient = useQueryClient();
  const mine = item.from_role === viewer;
  const mutation = useMutation({
    mutationFn: (data: Omit<TalkRequestAnswer, "invite_token">) =>
      answerTalkRequest(talkId, item.id, { ...data, invite_token: inviteToken }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["talk-requests", talkId] }),
  });

  return (
    <li className="rounded-card border p-4 space-y-2">
      <p className="text-sm text-muted-foreground">
        {mine ? "You asked" : `${partnerName} asked`} to talk about
      </p>
      <p className="font-medium">{item.goal}</p>
      {item.note && <p className="text-sm">&ldquo;{item.note}&rdquo;</p>}
      {item.times.length > 0 && item.status === "open" && (
        <ul className="text-sm text-muted-foreground list-disc pl-5">
          {item.times.map((time) => (
            <li key={time}>{formatRequestTime(time)}</li>
          ))}
        </ul>
      )}
      <p className="text-xs text-muted-foreground">
        {STATUS_TEXT[item.status]}
        {item.chosen_time ? ` for ${formatRequestTime(item.chosen_time)}` : ""}
        {item.reply ? `: "${item.reply}"` : ""}
      </p>

      {item.status === "open" && !mine && (
        <div className="flex flex-wrap gap-2">
          {item.times.length > 0 ? (
            item.times.map((time) => (
              <Button
                key={time}
                size="sm"
                disabled={mutation.isPending}
                onClick={() => mutation.mutate({ action: "accept", time })}
              >
                Accept {formatRequestTime(time)}
              </Button>
            ))
          ) : (
            <Button size="sm" disabled={mutation.isPending} onClick={() => mutation.mutate({ action: "accept" })}>
              Accept
            </Button>
          )}
          <Button
            size="sm"
            variant="outline"
            disabled={mutation.isPending}
            onClick={() => mutation.mutate({ action: "decline" })}
          >
            Decline
          </Button>
        </div>
      )}
      {item.status === "open" && mine && (
        <Button
          size="sm"
          variant="outline"
          disabled={mutation.isPending}
          onClick={() => mutation.mutate({ action: "withdraw" })}
        >
          Withdraw
        </Button>
      )}
      {item.status === "accepted" &&
        (viewer === "creator" ? (
          <Button asChild size="sm">
            <Link
              href={`/talks/new?from=${encodeURIComponent(talkId)}&request=${encodeURIComponent(item.id)}`}
            >
              Set up this call
            </Link>
          </Button>
        ) : (
          <p className="text-sm">{partnerName} will set up the call and send you the link.</p>
        ))}
      {item.status === "scheduled" && item.next_talk_id && viewer === "creator" && (
        <Button asChild size="sm" variant="outline">
          <Link href={`/talks/${encodeURIComponent(item.next_talk_id)}`}>Open the next call</Link>
        </Button>
      )}
      {mutation.error && (
        <p className="text-sm text-destructive" role="alert">
          {parseError(mutation.error).message}
        </p>
      )}
    </li>
  );
}

function AskForm({
  talkId,
  partnerName,
  inviteToken,
  onDone,
}: {
  talkId: string;
  partnerName: string;
  inviteToken?: string;
  onDone: () => void;
}) {
  const queryClient = useQueryClient();
  const [goal, setGoal] = React.useState("");
  const [note, setNote] = React.useState("");
  const [times, setTimes] = React.useState<string[]>(Array(MAX_TIMES).fill(""));
  const mutation = useMutation({
    mutationFn: () =>
      askForTalk(talkId, {
        invite_token: inviteToken,
        goal: goal.trim(),
        note: note.trim() || undefined,
        // datetime-local values are the reader's local time; send them as UTC.
        times: times.filter(Boolean).map((value) => new Date(value).toISOString()),
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["talk-requests", talkId] });
      onDone();
    },
  });

  return (
    <form
      className="space-y-3"
      onSubmit={(event) => {
        event.preventDefault();
        if (goal.trim()) mutation.mutate();
      }}
    >
      <div className="space-y-1">
        <Label htmlFor="talk-request-goal">What would you like to talk about?</Label>
        <Input
          id="talk-request-goal"
          value={goal}
          maxLength={MAX_GOAL}
          onChange={(event) => setGoal(event.target.value)}
          required
        />
      </div>
      <fieldset className="space-y-2">
        <legend className="text-sm font-medium">Suggest up to three times (optional)</legend>
        {times.map((value, index) => (
          <Input
            key={index}
            type="datetime-local"
            aria-label={`Suggested time ${index + 1}`}
            value={value}
            onChange={(event) =>
              setTimes((current) => current.map((t, i) => (i === index ? event.target.value : t)))
            }
          />
        ))}
      </fieldset>
      <div className="space-y-1">
        <Label htmlFor="talk-request-note">A short note for {partnerName} (optional)</Label>
        <Textarea
          id="talk-request-note"
          value={note}
          maxLength={MAX_NOTE}
          rows={2}
          onChange={(event) => setNote(event.target.value)}
        />
      </div>
      {mutation.error && (
        <p className="text-sm text-destructive" role="alert">
          {parseError(mutation.error).message}
        </p>
      )}
      <div className="flex gap-2">
        <Button type="submit" size="sm" disabled={mutation.isPending || !goal.trim()}>
          Send request
        </Button>
        <Button type="button" size="sm" variant="ghost" onClick={onDone}>
          Cancel
        </Button>
      </div>
    </form>
  );
}

/**
 * TalkRequests lets either person ask for the next talk once one has ended:
 * a goal, a few suggested times and a short note. Working something out
 * belongs in a facilitated talk, not a long message, so this is the way to
 * raise it between talks. Both people see the same requests.
 */
export function TalkRequests({
  talkId,
  partnerName,
  inviteToken,
}: {
  talkId: string;
  partnerName: string;
  inviteToken?: string;
}) {
  const [asking, setAsking] = React.useState(false);
  const { data } = useQuery({
    queryKey: ["talk-requests", talkId, inviteToken ?? ""],
    queryFn: () => listTalkRequests(talkId, inviteToken),
  });
  if (!data || (!data.can_ask && data.requests.length === 0)) return null;
  const viewer = data.role;
  const waiting = data.requests.some((r) => r.status === "open" && r.from_role === viewer);

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2 text-xl">
          <CalendarClock className="h-5 w-5" aria-hidden="true" />
          Ask for a call
        </CardTitle>
        <CardDescription>
          Something to work through? Suggest a call with {partnerName} instead of a long message. You both
          see the same request.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        {data.requests.length > 0 && (
          <ul className="space-y-3">
            {data.requests.map((item) => (
              <RequestItem
                key={item.id}
                item={item}
                talkId={talkId}
                viewer={viewer}
                partnerName={partnerName}
                inviteToken={inviteToken}
              />
            ))}
          </ul>
        )}
        {data.can_ask &&
          !waiting &&
          (asking ? (
            <AskForm
              talkId={talkId}
              partnerName={partnerName}
              inviteToken={inviteToken}
              onDone={() => setAsking(false)}
            />
          ) : (
            <Button size="sm" variant="outline" onClick={() => setAsking(true)}>
              Ask {partnerName} for a call
            </Button>
          ))}
      </CardContent>
    </Card>
  );
}
