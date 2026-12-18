"use client";

import * as React from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { CalendarDays, Flag, Home, Users, UserRound } from "lucide-react";
import { cn } from "@/lib/utils";
import { START_ACTIONS } from "./side-rail";

interface MobileNavProps {
  className?: string;
}

const MOBILE_NAV_ITEMS = [
  { href: "/hub", icon: Home, label: "Home" },
  { href: "/partners", icon: Users, label: "Partners" },
  { href: "/account", icon: UserRound, label: "Account" },
  { href: "/goals", icon: Flag, label: "Goals" },
  { href: "/events", icon: CalendarDays, label: "Events" },
] as const;

export function MobileNav({ className }: MobileNavProps) {
  const pathname = usePathname();

  return (
    <nav
      className={cn(
        "fixed bottom-0 left-0 right-0 z-50 flex md:hidden",
        "border-t bg-background/95 backdrop-blur supports-[backdrop-filter]:bg-background/80",
        "pb-[env(safe-area-inset-bottom)]",
        className
      )}
    >
      <div className="flex w-full items-center justify-around px-1 py-2 max-[359px]:px-0">
        {/* Home button */}
        <MobileNavItem
          href={MOBILE_NAV_ITEMS[0].href}
          icon={MOBILE_NAV_ITEMS[0].icon}
          label={MOBILE_NAV_ITEMS[0].label}
          isActive={pathname.startsWith(MOBILE_NAV_ITEMS[0].href)}
        />

        {/* Centre: the two things to start, Write and Call */}
        <div
          role="group"
          aria-label="Start something"
          className="-mt-7 flex shrink-0 items-start gap-1.5 rounded-full bg-background/95 px-1.5 pt-1 max-[359px]:gap-1 max-[359px]:px-1"
        >
          {START_ACTIONS.map(({ href, icon: Icon, label }) => (
            <Link
              key={href}
              href={href}
              className={cn(
                "group flex flex-col items-center gap-0.5 rounded-2xl text-[11px] font-semibold text-foreground",
                "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2"
              )}
            >
              <span
                className={cn(
                  "flex h-12 w-12 items-center justify-center rounded-full max-[359px]:h-11 max-[359px]:w-11",
                  "bg-secondary text-secondary-foreground shadow-elevated",
                  "transition-colors group-hover:bg-secondary/90"
                )}
              >
                <Icon className="h-5 w-5" aria-hidden="true" />
              </span>
              {label}
            </Link>
          ))}
        </div>

        {/* Partners button */}
        <MobileNavItem
          href={MOBILE_NAV_ITEMS[1].href}
          icon={MOBILE_NAV_ITEMS[1].icon}
          label={MOBILE_NAV_ITEMS[1].label}
          isActive={pathname.startsWith(MOBILE_NAV_ITEMS[1].href)}
        />

        {/* Events button */}
        <MobileNavItem
          href={MOBILE_NAV_ITEMS[4].href}
          icon={MOBILE_NAV_ITEMS[4].icon}
          label={MOBILE_NAV_ITEMS[4].label}
          isActive={pathname.startsWith(MOBILE_NAV_ITEMS[4].href)}
        />

        {/* Goals button */}
        <MobileNavItem
          href={MOBILE_NAV_ITEMS[3].href}
          icon={MOBILE_NAV_ITEMS[3].icon}
          label={MOBILE_NAV_ITEMS[3].label}
          isActive={pathname.startsWith(MOBILE_NAV_ITEMS[3].href)}
        />

        {/* Account button */}
        <MobileNavItem
          href={MOBILE_NAV_ITEMS[2].href}
          icon={MOBILE_NAV_ITEMS[2].icon}
          label={MOBILE_NAV_ITEMS[2].label}
          isActive={pathname.startsWith(MOBILE_NAV_ITEMS[2].href)}
        />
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

function MobileNavItem({
  href,
  icon: Icon,
  label,
  isActive = false,
}: MobileNavItemProps) {
  return (
    <Link
      href={href}
      className={cn(
        "flex min-h-11 min-w-11 flex-col items-center justify-center gap-1 px-1 py-2 text-xs transition-colors",
        // Seven things across a 320px screen
        "max-[359px]:px-0 max-[359px]:text-[10px]",
        "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring rounded-lg",
        isActive ? "text-foreground" : "text-muted-foreground hover:text-foreground"
      )}
    >
      <Icon className={cn("h-5 w-5", isActive && "text-secondary")} />
      <span className={cn(isActive && "font-medium")}>{label}</span>
    </Link>
  );
}
