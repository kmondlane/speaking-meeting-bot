"use client";

import { useQuery } from "@tanstack/react-query";
import { listPartners } from "@/lib/api";
import { PartnerAvatar } from "@/components/partners/partner-avatar";

/**
 * Someone's picture beside their name, where only their id is at hand (a goal,
 * a call). Whether they have one comes from your people; until that is known,
 * and for someone without a picture, it is the first letter of their name.
 */
export function PersonPicture({
  partnerId,
  name,
  className,
}: {
  partnerId?: string | null;
  name: string;
  className?: string;
}) {
  const { data } = useQuery({
    queryKey: ["partners"],
    queryFn: listPartners,
    enabled: Boolean(partnerId),
    retry: false,
  });
  const person = data?.partners.find((p) => p.id === partnerId);
  return (
    <PartnerAvatar
      partnerId={partnerId ?? ""}
      name={name}
      hasPhoto={person?.has_photo ?? false}
      className={className}
    />
  );
}
