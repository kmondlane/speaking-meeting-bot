"use client";

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { ArrowRight } from "lucide-react";
import { listOccasions } from "@/lib/api";
import type { OccasionSummary } from "@/lib/api/types";
import { cn } from "@/lib/utils";
import { Sprig } from "./sprig";

/** What stands out: who is waiting, then how far you've got. */
export function standing({ wish, said_count, waiting_count, people_count }: OccasionSummary): string {
  if (waiting_count > 0) {
    return `${waiting_count === 1 ? "1 person" : `${waiting_count} people`} wished you ${wish}`;
  }
  if (said_count > 0) return `You wished ${said_count} of ${people_count} ${wish}`;
  return `Wish your people ${wish}`;
}

/**
 * Around a holiday, the way to its page, on Home under the graph
 * (core/occasions.py says when). Nothing the rest of the year.
 */
export function OccasionBanner({ className }: { className?: string }) {
  const { data } = useQuery({
    queryKey: ["occasions"],
    queryFn: listOccasions,
    // You come back here after writing to people: count them again.
    refetchOnMount: "always",
    retry: false,
  });
  const occasions = data?.occasions ?? [];
  if (occasions.length === 0) return null;
  return (
    <div className={cn("space-y-3", className)}>
      {occasions.map((occasion) => (
        <Link
          key={occasion.id}
          href={`/occasions/${occasion.id}`}
          data-testid="occasion-banner"
          className="flex min-h-20 items-center gap-4 rounded-[24px] bg-gradient-to-br from-[#4B7059] to-[#3D5C4A] px-5 py-4 text-white shadow-card transition-shadow hover:shadow-elevated focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 md:px-7"
        >
          <Sprig occasionId={occasion.id} className="h-12 w-auto shrink-0" />
          <span className="min-w-0 flex-1">
            <span className="block font-serif text-xl font-semibold leading-tight md:text-2xl">
              {occasion.greetings[0]}
            </span>
            <span className="mt-0.5 block text-sm">{standing(occasion)}</span>
          </span>
          <ArrowRight className="h-5 w-5 shrink-0" aria-hidden="true" />
        </Link>
      ))}
    </div>
  );
}
