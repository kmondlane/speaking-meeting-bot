"use client";

import * as React from "react";
import { useRouter } from "next/navigation";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { parseError } from "@/lib/api";
import { deleteTalk } from "@/lib/api/talks";

/**
 * DeleteTalk lets the creator remove a talk and everything kept from it:
 * summary, follow-ups and notes, check-ins, any email address, and the
 * recording at MeetingBaas. It asks once before deleting, because it can't be
 * undone. RecordingDeletions says so when the recording isn't gone yet. When
 * it wasn't asked for at all, nothing else will, so it says so here.
 */
export function DeleteTalk({ talkId, partnerName }: { talkId: string; partnerName: string }) {
  const router = useRouter();
  const queryClient = useQueryClient();
  const [confirming, setConfirming] = React.useState(false);
  const mutation = useMutation({
    mutationFn: () => deleteTalk(talkId),
    onSuccess: (result) => {
      queryClient.invalidateQueries({ queryKey: ["partners"] });
      queryClient.invalidateQueries({ queryKey: ["talks"] });
      queryClient.invalidateQueries({ queryKey: ["recording-deletions"] });
      if (result?.recording !== "not_asked") router.push("/hub");
    },
  });

  if (mutation.data?.recording === "not_asked") {
    return (
      <div role="status" className="space-y-2 rounded-card border p-4 text-sm">
        <p>
          The call is deleted here, but this copy of Diadi has no record of making its recording, so it
          didn&apos;t ask for it to be deleted.
        </p>
        <Button variant="outline" size="sm" onClick={() => router.push("/hub")}>
          Go to Home
        </Button>
      </div>
    );
  }

  if (!confirming) {
    return (
      <Button variant="ghost" size="sm" className="w-full text-muted-foreground" onClick={() => setConfirming(true)}>
        <Trash2 className="mr-1 h-4 w-4" aria-hidden="true" />
        Delete this call
      </Button>
    );
  }
  return (
    <div className="space-y-2 rounded-card border p-4 text-sm">
      <p>
        This deletes the call&apos;s summary, follow-ups, notes and check-ins for you and {partnerName}, and
        their invite link stops working. If the call was recorded, it also deletes the recording and
        transcript MeetingBaas holds, and any copy of the transcript Diadi keeps. You can&apos;t undo it. If MeetingBaas can&apos;t delete them right
        away, Diadi keeps asking, and Home and Settings say so until they&apos;re gone.
      </p>
      <div className="flex gap-2">
        <Button variant="destructive" size="sm" disabled={mutation.isPending} onClick={() => mutation.mutate()}>
          Delete for good
        </Button>
        <Button variant="outline" size="sm" onClick={() => setConfirming(false)}>
          Keep it
        </Button>
      </div>
      {mutation.isError && (
        <p role="alert" className="text-status-error">
          {parseError(mutation.error).message}
        </p>
      )}
    </div>
  );
}
