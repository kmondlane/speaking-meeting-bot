"use client";

import * as React from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { CalendarDays, Flag, Home, Users } from "lucide-react";
import { cn } from "@/lib/utils";
import { StartMenu } from "./start-menu";

interface MobileNavProps {
  /** In the live room: under the room's own controls, so nothing overlaps them. */
  docked?: boolean;
  className?: string;
}

const BEFORE = [
  { href: "/hub", icon: Home, label: "Home" },
  { href: "/partners", icon: Users, label: "Partners" },
] as const;

const AFTER = [
  { href: "/coming-up", icon: CalendarDays, label: "Coming up" },
  { href: "/goals", icon: Flag, label: "Goals" },
] as const;

/**
 * The phone's bottom bar: two places, the button that starts a message
 * or a call, and two more places. Your account is in the top corner of those
 * four pages instead (AccountAvatar).
 */
export function MobileNav({ docked = false, className }: MobileNavProps) {
  const pathname = usePathname() ?? "";
  const item = (it: { href: string; icon: React.ElementType; label: string }) => (
    <MobileNavItem key={it.href} {...it} isActive={pathname.startsWith(it.href)} />
  );

  return (
    <nav
      aria-label="Bottom navigation"
      className={cn(
        "z-50 border-t pb-[env(safe-area-inset-bottom)] md:hidden print:hidden",
        docked
          ? "relative shrink-0 border-white/10"
          : "fixed bottom-0 left-0 right-0 bg-background/95 backdrop-blur supports-[backdrop-filter]:bg-background/80",
        className,
      )}
    >
      <div className="grid w-full grid-cols-5 items-center px-1 py-2">
        {BEFORE.map(item)}
        <StartMenu
          side="top"
          className={cn(
            "justify-self-center",
            !docked && "-mt-7 rounded-full bg-background/95 px-1.5 pt-1",
          )}
        />
        {AFTER.map(item)}
      </div>
    </nav>
  );
}

interface MobileNavItemProps {
  href: string;
  icon: React.ElementType;
  label: string;
  isActive?: boolean;
}

function MobileNavItem({ href, icon: Icon, label, isActive = false }: MobileNavItemProps) {
  return (
    <Link
      href={href}
      aria-current={isActive ? "page" : undefined}
      className={cn(
        "flex min-h-11 min-w-11 flex-col items-center justify-center gap-1 rounded-lg px-1 py-2 text-xs transition-colors",
        "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
        isActive ? "text-foreground" : "text-muted-foreground hover:text-foreground",
      )}
    >
      <Icon className={cn("h-5 w-5", isActive && "text-secondary")} aria-hidden="true" />
      <span className={cn("whitespace-nowrap", isActive && "font-medium")}>{label}</span>
    </Link>
  );
}
