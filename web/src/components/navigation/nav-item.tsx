"use client";

import * as React from "react";
import Link from "next/link";
import { cn } from "@/lib/utils";
import type { LucideIcon } from "lucide-react";

export interface NavItemProps {
  href: string;
  icon: LucideIcon;
  label: string;
  isActive?: boolean;
}

/**
 * One place to go in the side rail. The label always shows: under the icon in
 * the narrow rail, beside it in the wide one. Where you are is sage, as in the
 * Stitch bottom bar.
 */
export function NavItem({ href, icon: Icon, label, isActive = false }: NavItemProps) {
  return (
    <Link
      href={href}
      aria-current={isActive ? "page" : undefined}
      className={cn(
        "group flex flex-col items-center gap-1 rounded-2xl py-1 text-[11px] font-semibold transition-colors",
        "rail:flex-row rail:gap-3 rail:rounded-full rail:px-4 rail:py-3 rail:text-sm",
        "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
        isActive
          ? "text-foreground rail:bg-primary rail:text-primary-foreground"
          : "text-muted-foreground hover:text-foreground rail:hover:bg-muted",
      )}
    >
      <span
        className={cn(
          "flex h-9 w-14 items-center justify-center rounded-full transition-colors rail:h-auto rail:w-auto rail:bg-transparent",
          isActive
            ? "bg-primary text-primary-foreground"
            : "group-hover:bg-muted rail:group-hover:bg-transparent",
        )}
      >
        <Icon className="h-5 w-5 shrink-0" aria-hidden="true" />
      </span>
      {label}
    </Link>
  );
}
