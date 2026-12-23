"use client";

import { SafetyFold } from "@/components/safety/safety-help";
import type { ParticipantRole } from "@/types/talk";
import { CheckInPrompt } from "./check-in-prompt";
import { DeleteTalk } from "./delete-talk";
import { FollowUps } from "./follow-ups";
import { RememberToggle } from "./remember-toggle";
import { TalkRequests } from "./talk-requests";
import { Transcript } from "./transcript";
import { WhatsAppChat } from "./whatsapp-chat";

interface AfterTalkProps {
  talkId: string;
  partnerName: string;
  rememberedBy: ParticipantRole[];
  /** Set when the invited partner views this from their invite link. */
  inviteToken?: string;
}

/**
 * AfterTalk is what either person can do once a talk ends: follow up on what
 * was agreed, check in on how it felt, and choose whether Diadi may link this
 * talk with their others, and join a WhatsApp chat for messages between
 * talks. Both people get the same controls, and the same folded help.
 */
export function AfterTalk({ talkId, partnerName, rememberedBy, inviteToken }: AfterTalkProps) {
  return (
    <>
      <FollowUps talkId={talkId} partnerName={partnerName} inviteToken={inviteToken} />
      <TalkRequests talkId={talkId} partnerName={partnerName} inviteToken={inviteToken} />
      <Transcript talkId={talkId} inviteToken={inviteToken} />
      <WhatsAppChat talkId={talkId} inviteToken={inviteToken} />
      <CheckInPrompt talkId={talkId} partnerName={partnerName} inviteToken={inviteToken} />
      <RememberToggle
        talkId={talkId}
        partnerName={partnerName}
        rememberedBy={rememberedBy}
        inviteToken={inviteToken}
      />
      {/* On every call, so it tells nobody anything about this one. */}
      <SafetyFold />
      {!inviteToken && <DeleteTalk talkId={talkId} partnerName={partnerName} />}
    </>
  );
}
