import { cn } from '@/lib/utils';

/** Who wrote the summary, or that it is still being written. Both people see the same. */
export function SummaryNote({
  writing,
  fromTranscript,
  className,
}: {
  writing?: boolean;
  fromTranscript?: boolean;
  className?: string;
}) {
  if (!writing && !fromTranscript) return null;
  return (
    <p role="status" className={cn('text-sm text-muted-foreground', className)}>
      {writing
        ? "The summary is being written from the call's transcript. Until it's ready, you see only what's known about the call."
        : "AI wrote this from the call's transcript. It can be wrong. You can remove an agreement or action that isn't right."}
    </p>
  );
}

/** On an older summary, and what came from it, that no one wrote from what was said. */
export function UnheardLabel({ className }: { className?: string }) {
  return <p className={cn('text-sm font-semibold', className)}>Written without hearing the call</p>;
}
