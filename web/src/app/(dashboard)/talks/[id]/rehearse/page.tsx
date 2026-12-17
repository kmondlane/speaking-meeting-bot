"use client";

import { useParams } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { getTalk, parseError } from "@/lib/api";
import { Rehearsal } from "@/components/prep/rehearsal";

/** Rehearse a talk you started. */
export default function RehearseTalkPage() {
  const { id } = useParams<{ id: string }>();
  const talk = useQuery({ queryKey: ["prepare-talk", id], queryFn: () => getTalk(id) });

  if (talk.isError) {
    return (
      <p role="alert" className="p-8 text-destructive">
        {parseError(talk.error).message}
      </p>
    );
  }
  if (!talk.data) return <p className="p-8 text-muted-foreground">Loading…</p>;
  return (
    <Rehearsal
      talkId={talk.data.id}
      goal={talk.data.goal}
      otherName={talk.data.partner_name}
      backHref={`/talks/${encodeURIComponent(talk.data.id)}/prepare`}
    />
  );
}
