"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  Home,
  Users,
  UserRound,
  PenLine,
  Phone,
  Flag,
  CalendarDays,
} from "lucide-react";
import { cn } from "@/lib/utils";
import { NavItem } from "./nav-item";

interface SideRailProps {
  className?: string;
}

/**
 * The two things to start, where "New Talk" used to be (Kris, 2026-12-18):
 * a message (found with Diadi's help, sent by you), which comes first because
 * most things only need one, or a call (Diadi joins you both and facilitates).
 */
export const START_ACTIONS = [
  { href: "/write", icon: PenLine, label: "Write", hint: "Write to someone" },
  { href: "/talks/new", icon: Phone, label: "Call", hint: "Plan a call with someone" },
] as const;

const NAV_ITEMS = [
  { href: "/hub", icon: Home, label: "Dashboard" },
  { href: "/partners", icon: Users, label: "Partners" },
  { href: "/events", icon: CalendarDays, label: "Events" },
  { href: "/goals", icon: Flag, label: "Goals" },
  { href: "/account", icon: UserRound, label: "Account" },
] as const;

/**
 * The app's navigation from tablet up: the Stitch bottom bar (a white, floating,
 * rounded panel, sage where you are) stood on its side. It is as tall as the
 * window and stays put while the page scrolls. Labels always show, under the
 * icons until there's room beside them (the "rail" breakpoint).
 */
export function SideRail({ className }: SideRailProps) {
  const pathname = usePathname() ?? "";

  return (
    <aside
      className={cn(
        "sticky top-0 hidden h-screen w-24 shrink-0 self-start py-4 pl-4 supports-[height:100dvh]:h-[100dvh] md:block rail:w-[248px] print:hidden",
        className,
      )}
    >
      <div className="flex h-full flex-col overflow-y-auto rounded-[2rem] border border-border/60 bg-card px-2 py-5 text-card-foreground shadow-card rail:px-4 rail:py-6">
        <span className="text-center font-serif text-lg font-bold rail:px-4 rail:text-left rail:text-2xl">
          Diadi
        </span>

        <nav aria-label="Main navigation" className="mt-5 space-y-2 rail:mt-8 rail:space-y-1">
          {NAV_ITEMS.map((item) => (
            <NavItem
              key={item.href}
              href={item.href}
              icon={item.icon}
              label={item.label}
              isActive={pathname.startsWith(item.href)}
            />
          ))}
        </nav>

        <div
          role="group"
          aria-label="Start something"
          className="mt-auto flex flex-col gap-2 pt-6 rail:flex-row"
        >
          {START_ACTIONS.map(({ href, icon: Icon, label, hint }) => (
            <Link
              key={href}
              href={href}
              title={hint}
              aria-current={pathname === href ? "page" : undefined}
              className={cn(
                "group flex flex-col items-center gap-1 rounded-2xl text-[11px] font-semibold",
                "rail:min-h-12 rail:flex-1 rail:flex-row rail:justify-center rail:gap-2 rail:rounded-full rail:bg-secondary rail:text-sm rail:text-secondary-foreground rail:transition-colors rail:hover:bg-secondary/90",
                "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:ring-offset-card",
              )}
            >
              <span className="flex h-11 w-11 items-center justify-center rounded-full bg-secondary text-secondary-foreground transition-colors group-hover:bg-secondary/90 rail:h-auto rail:w-auto rail:bg-transparent rail:group-hover:bg-transparent">
                <Icon className="h-5 w-5 rail:h-4 rail:w-4" aria-hidden="true" />
              </span>
              {label}
            </Link>
          ))}
        </div>
      </div>
    </aside>
  );
}
