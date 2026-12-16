"use client";

import * as React from "react";
import { useQuery } from "@tanstack/react-query";
import { cn } from "@/lib/utils";
import { fetchPartnerPhoto } from "@/lib/api";

interface PartnerAvatarProps {
  partnerId: string;
  name: string;
  hasPhoto: boolean;
  className?: string;
}

/**
 * A partner's picture, or the first letter of their name. The picture is
 * fetched with your session, because only you can see it.
 */
export function PartnerAvatar({ partnerId, name, hasPhoto, className }: PartnerAvatarProps) {
  const { data: blob } = useQuery({
    queryKey: ["partner-photo", partnerId],
    queryFn: () => fetchPartnerPhoto(partnerId),
    enabled: hasPhoto,
    retry: false,
    staleTime: 5 * 60_000,
  });
  const [src, setSrc] = React.useState<string | null>(null);
  React.useEffect(() => {
    if (!blob) {
      setSrc(null);
      return;
    }
    const url = URL.createObjectURL(blob);
    setSrc(url);
    return () => URL.revokeObjectURL(url);
  }, [blob]);

  return (
    <span
      className={cn(
        "relative inline-flex h-12 w-12 shrink-0 items-center justify-center overflow-hidden rounded-full bg-primary/15 font-serif text-lg font-semibold text-secondary",
        className,
      )}
      aria-hidden="true"
    >
      {src && hasPhoto ? (
        // eslint-disable-next-line @next/next/no-img-element -- a blob URL, not an optimisable asset
        <img src={src} alt="" className="h-full w-full object-cover" data-testid="partner-photo" />
      ) : (
        (name.trim().charAt(0) || "?").toUpperCase()
      )}
    </span>
  );
}
