"use client";

import { useQuery } from "@tanstack/react-query";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { getTranscript } from "@/lib/api/talks";

/**
 * The transcript Diadi kept of a call, for the two people in it. Nothing for a
 * call set up before there was a choice of what is kept.
 */
export function Transcript({ talkId, inviteToken }: { talkId: string; inviteToken?: string }) {
  const { data } = useQuery({
    queryKey: ["transcript", talkId, inviteToken],
    queryFn: () => getTranscript(talkId, inviteToken),
    refetchInterval: (query) => (query.state.data?.status === "waiting" ? 15_000 : false),
  });
  if (!data || data.status === "not_offered") return null;
  const until = data.delete_on
    ? `Diadi deletes it on ${new Date(data.delete_on).toLocaleDateString(undefined, {
        dateStyle: "long",
      })}.`
    : "It's kept until the person who set up this call deletes it.";

  return (
    <Card data-testid="transcript">
      <CardHeader>
        <CardTitle className="font-serif text-xl">Transcript</CardTitle>
      </CardHeader>
      <CardContent className="space-y-3 text-sm">
        {data.status === "kept" && (
          <>
            <p className="text-muted-foreground">Only the two of you see it here. {until}</p>
            <ol
              className="max-h-96 space-y-2 overflow-y-auto"
              tabIndex={0}
              aria-label="What was said"
            >
              {data.lines.map((line, index) => (
                <li key={index}>
                  {line.speaker && <span className="font-medium">{line.speaker}: </span>}
                  {line.text}
                </li>
              ))}
            </ol>
          </>
        )}
        {data.status === "waiting" && (
          <p className="text-muted-foreground">
            It isn&apos;t here yet. Diadi adds it once the call has been written out.
          </p>
        )}
        {data.status === "deleted" && (
          <p className="text-muted-foreground">
            The days chosen for this call are up, so the transcript is deleted.
          </p>
        )}
        {data.status === "none" && (
          <p className="text-muted-foreground">Diadi has no transcript of this call.</p>
        )}
      </CardContent>
    </Card>
  );
}
