"use client";

import * as React from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  Home,
  Users,
  UserRound,
  ChevronLeft,
  ChevronRight,
  PenLine,
  Phone,
  Flag,
  CalendarDays,
} from "lucide-react";
import { cn } from "@/lib/utils";
import { NavItem, NavItemButton } from "./nav-item";
import { Button } from "@/components/ui/button";

interface SideRailProps {
  className?: string;
  defaultExpanded?: boolean;
  onExpandedChange?: (expanded: boolean) => void;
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

export function SideRail({
  className,
  defaultExpanded = false,
  onExpandedChange,
}: SideRailProps) {
  const [isExpanded, setIsExpanded] = React.useState(defaultExpanded);
  const pathname = usePathname();

  const handleToggleExpanded = () => {
    const newExpanded = !isExpanded;
    setIsExpanded(newExpanded);
    onExpandedChange?.(newExpanded);
  };

  return (
    <aside
      className={cn(
        "hidden md:flex flex-col border-r bg-sidebar text-sidebar-foreground transition-all duration-300",
        isExpanded ? "w-64" : "w-16",
        className
      )}
    >
      {/* Logo area */}
      <div
        className={cn(
          "flex h-16 items-center border-b px-4",
          isExpanded ? "justify-between" : "justify-center"
        )}
      >
        {isExpanded && (
          <span className="font-serif text-lg font-semibold">Diadi</span>
        )}
        <button
          type="button"
          onClick={handleToggleExpanded}
          className="rounded-lg p-1.5 hover:bg-sidebar-accent transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:ring-offset-sidebar"
          aria-label={isExpanded ? "Collapse sidebar" : "Expand sidebar"}
          aria-expanded={isExpanded}
          aria-controls="sidebar-navigation"
        >
          {isExpanded ? (
            <ChevronLeft className="h-5 w-5" aria-hidden="true" />
          ) : (
            <ChevronRight className="h-5 w-5" aria-hidden="true" />
          )}
        </button>
      </div>

      {/* Navigation */}
      <nav
        id="sidebar-navigation"
        aria-label="Main navigation"
        className="flex-1 space-y-1 px-2 py-4"
      >
        {NAV_ITEMS.map((item) => (
          <NavItem
            key={item.href}
            href={item.href}
            icon={item.icon}
            label={item.label}
            isActive={pathname.startsWith(item.href)}
            isExpanded={isExpanded}
          />
        ))}
      </nav>

      {/* Write and Call */}
      <div
        role="group"
        aria-label="Start something"
        className={cn("border-t p-4", isExpanded ? "grid grid-cols-2 gap-2" : "space-y-2")}
      >
        {START_ACTIONS.map(({ href, icon: Icon, label, hint }) =>
          isExpanded ? (
            <Button key={href} asChild className="w-full" variant="secondary">
              <Link href={href} title={hint}>
                <Icon className="h-4 w-4" aria-hidden="true" />
                <span>{label}</span>
              </Link>
            </Button>
          ) : (
            <Button
              key={href}
              asChild
              size="icon"
              variant="secondary"
              className="w-full"
              title={hint}
            >
              <Link href={href} aria-label={label}>
                <Icon className="h-5 w-5" aria-hidden="true" />
              </Link>
            </Button>
          ),
        )}
      </div>

      {/* Collapse button (expanded state) */}
      {isExpanded && (
        <div className="border-t px-4 py-3">
          <NavItemButton
            icon={ChevronLeft}
            label="Collapse"
            isExpanded={isExpanded}
            onClick={handleToggleExpanded}
          />
        </div>
      )}
    </aside>
  );
}
