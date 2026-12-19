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
 * One place to go in the side rail: an icon, with its name beside it when the
 * rail is open. Where you are is sage, as in the Stitch bottom bar.
 */
export function NavItem({ href, icon: Icon, label, isActive = false }: NavItemProps) {
  return (
    <Link
      href={href}
      aria-current={isActive ? "page" : undefined}
      data-tip={label}
      className={cn(
        "flex h-11 items-center gap-3 whitespace-nowrap rounded-full px-3 text-sm font-semibold transition-colors",
        "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring",
        isActive
          ? "bg-primary text-primary-foreground"
          : "text-muted-foreground hover:bg-muted hover:text-foreground",
      )}
    >
      <Icon className="h-5 w-5 shrink-0" aria-hidden="true" />
      <span className="sr-only rail-open:not-sr-only rail-open:whitespace-nowrap">{label}</span>
    </Link>
  );
}
