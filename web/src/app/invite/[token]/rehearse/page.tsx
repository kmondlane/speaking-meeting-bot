"use client";

import { useParams } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { getTalkByInviteToken, parseError } from "@/lib/api";
import { Rehearsal } from "@/components/prep/rehearsal";

/** Rehearse a talk you were invited to. */
export default function RehearseInvitedTalkPage() {
  const { token } = useParams<{ token: string }>();
  const talk = useQuery({ queryKey: ["talk", "invite", token], queryFn: () => getTalkByInviteToken(token) });

  if (talk.isError) {
    return (
      <p role="alert" className="p-8 text-destructive">
        {parseError(talk.error).message}
      </p>
    );
  }
  if (!talk.data) return <p className="p-8 text-muted-foreground">Loading…</p>;
  const creator = talk.data.participants?.find((p) => p.role === "creator")?.name || "Someone";
  return (
    <main className="min-h-screen bg-background">
      <Rehearsal
        talkId={talk.data.id}
        goal={talk.data.goal}
        otherName={creator}
        inviteToken={token}
        backHref={`/invite/${encodeURIComponent(token)}/prepare`}
      />
    </main>
  );
}
