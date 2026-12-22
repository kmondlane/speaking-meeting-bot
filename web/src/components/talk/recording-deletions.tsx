"use client";

import { useQuery } from "@tanstack/react-query";
import { Disc } from "lucide-react";
import { getRecordingDeletions } from "@/lib/api/talks";
import { cn } from "@/lib/utils";

/**
 * Says when MeetingBaas hasn't confirmed deleting the recording of a call you
 * deleted. Diadi keeps asking, and this goes away by itself once they are all
 * gone, so it shows nothing nearly always.
 */
export function RecordingDeletions({ className }: { className?: string }) {
  const { data } = useQuery({
    queryKey: ["recording-deletions"],
    queryFn: getRecordingDeletions,
    refetchInterval: (query) =>
      query.state.data && query.state.data.waiting + query.state.data.not_found > 0 ? 60_000 : false,
  });
  const waiting = data?.waiting ?? 0;
  const notFound = data?.not_found ?? 0;
  if (waiting + notFound === 0) return null;

  return (
    <div
      role="status"
      data-testid="recording-deletions"
      className={cn("flex gap-3 rounded-card border bg-card p-4 text-sm", className)}
    >
      <Disc className="h-5 w-5 shrink-0 text-muted-foreground" aria-hidden="true" />
      <div className="space-y-2">
        {waiting > 0 && (
          <p>
            {waiting === 1
              ? "The recording and transcript of a call you deleted haven’t been deleted yet."
              : `The recordings and transcripts of ${waiting} calls you deleted haven’t been deleted yet.`}{" "}
            MeetingBaas, which holds them, hasn&apos;t confirmed it. Diadi keeps asking until it does.
          </p>
        )}
        {notFound > 0 && (
          <p>
            {notFound === 1
              ? "MeetingBaas says it can’t find the recording of a call you deleted,"
              : `MeetingBaas says it can’t find the recordings of ${notFound} calls you deleted,`}{" "}
            so Diadi can&apos;t confirm that it&apos;s gone. Diadi keeps asking.
          </p>
        )}
      </div>
    </div>
  );
}
