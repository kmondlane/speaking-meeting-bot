"use client";

import * as React from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { cn } from "@/lib/utils";
import { Switch } from "@/components/ui/switch";
import { parseError, setPartnerMemory, setTalkMemory } from "@/lib/api";
import type { ParticipantRole } from "@/types/talk";

const EXPLAINER =
  "This call counts towards your status, with your other calls, so you can both see how things are going over time. " +
  "It only does this when you both turn it on, and either of you can turn it off at any time.";

interface RememberToggleProps {
  partnerName: string;
  /** Who has it on for this talk now. */
  rememberedBy: ParticipantRole[];
  /** One talk: the creator (session) or the partner (invite token). */
  talkId?: string;
  inviteToken?: string;
  /** Or every talk with a partner, from the creator's partner page. */
  partnerId?: string;
  className?: string;
}

/**
 * RememberToggle is the opt-in for cross-session memory. Diadi keeps data per
 * talk by default; linking talks over time needs both people to agree.
 */
export function RememberToggle({
  partnerName,
  rememberedBy,
  talkId,
  inviteToken,
  partnerId,
  className,
}: RememberToggleProps) {
  const queryClient = useQueryClient();
  const role: ParticipantRole = inviteToken ? "invitee" : "creator";
  const otherRole: ParticipantRole = role === "creator" ? "invitee" : "creator";
  const [on, setOn] = React.useState(rememberedBy.includes(role));
  const otherOn = rememberedBy.includes(otherRole);

  const mutation = useMutation({
    mutationFn: async (remember: boolean): Promise<void> => {
      if (partnerId) await setPartnerMemory(partnerId, remember);
      else await setTalkMemory(talkId as string, { remember, invite_token: inviteToken });
    },
    onMutate: (remember) => setOn(remember),
    onError: () => setOn((current) => !current),
    onSettled: () => {
      queryClient.invalidateQueries({ queryKey: ["partners"] });
      queryClient.invalidateQueries({ queryKey: ["talk"] });
    },
  });

  const id = `remember-${partnerId ?? talkId}`;
  let state: string;
  if (partnerId) {
    state = on
      ? `On for your calls with ${partnerName}. Each call counts once ${partnerName} turns it on too.`
      : "Off: Diadi treats each call on its own.";
  } else if (on && otherOn) {
    state = "You've both turned it on for this call.";
  } else if (on) {
    state = `On for you. ${partnerName} hasn't turned it on yet.`;
  } else if (otherOn) {
    state = `${partnerName} has turned it on. It counts only if you do too.`;
  } else {
    state = "Off: Diadi treats this call on its own.";
  }

  return (
    <div className={cn("flex items-start gap-3 rounded-card border p-4", className)}>
      <Switch
        id={id}
        checked={on}
        disabled={mutation.isPending}
        onCheckedChange={(checked) => mutation.mutate(checked)}
        className="-mt-2 md:mt-0.5"
      />
      <div className="space-y-1">
        <label htmlFor={id} className="text-sm font-medium">
          Remember our calls
        </label>
        <p className="text-sm text-muted-foreground">{EXPLAINER}</p>
        <p className="text-sm">{state}</p>
        {mutation.isError && (
          <p role="alert" className="text-sm text-status-error">
            {parseError(mutation.error).message}
          </p>
        )}
      </div>
    </div>
  );
}
