"use client";

import * as React from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { CalendarDays, Flag, Home, PanelLeft, Users } from "lucide-react";
import { RailAccount } from "@/components/account";
import { cn } from "@/lib/utils";
import { NavItem } from "./nav-item";
import { START_ACTIONS, StartMenu } from "./start-menu";
import { useRail } from "./use-rail";

interface SideRailProps {
  className?: string;
}

const NAV_ITEMS = [
  { href: "/hub", icon: Home, label: "Dashboard" },
  { href: "/partners", icon: Users, label: "Partners" },
  { href: "/coming-up", icon: CalendarDays, label: "Coming up" },
  { href: "/goals", icon: Flag, label: "Goals" },
] as const;

/**
 * The app's navigation from tablet up: the Stitch bottom bar (a white, floating,
 * rounded panel, sage where you are) stood on its side. It is as tall as the
 * window and stays put while the page scrolls.
 *
 * Laid out like the assistants people already keep open all day: something new
 * at the top, places below it, you at the foot, and one quiet switch between
 * the full panel and a thin strip of icons. Open or thin is all in CSS (the
 * "rail-open" variant), so it's right before the page wakes up.
 */
export function SideRail({ className }: SideRailProps) {
  const pathname = usePathname() ?? "";
  const { open, toggle } = useRail();
  const { tip, handlers } = useTips();

  return (
    <aside
      className={cn(
        "sticky top-0 z-40 hidden h-screen w-[4.75rem] shrink-0 self-start py-4 pl-4 supports-[height:100dvh]:h-[100dvh] md:block rail-open:w-[248px] print:hidden",
        "transition-[width] duration-200 ease-out motion-reduce:transition-none",
        className,
      )}
      {...handlers}
    >
      <div
        id="side-rail"
        className="flex h-full flex-col overflow-y-auto overflow-x-hidden rounded-[1.875rem] border border-border/60 bg-card px-[7px] py-2 text-card-foreground shadow-card [scrollbar-width:none] rail-open:px-3 rail-open:py-3"
      >
        <div className="flex h-11 shrink-0 items-center justify-between">
          <span className="hidden pl-3 font-serif text-2xl font-bold rail-open:block">Diadi</span>
          <button
            type="button"
            onClick={toggle}
            aria-expanded={open}
            aria-controls="side-rail"
            aria-keyshortcuts="Control+B Meta+B"
            aria-label={open ? "Collapse navigation" : "Expand navigation"}
            data-tip="Expand navigation"
            className="flex h-11 w-11 shrink-0 items-center justify-center rounded-full text-muted-foreground transition-colors hover:bg-muted hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring"
          >
            <PanelLeft className="h-[18px] w-[18px]" aria-hidden="true" />
          </button>
        </div>

        {/* Write and Call: side by side when open, one button when thin */}
        <StartMenu side="right" className="mt-3 shrink-0 rail-open:hidden" />
        <div
          role="group"
          aria-label="Start something"
          className="mt-4 hidden shrink-0 gap-2 rail-open:flex"
        >
          {START_ACTIONS.map(({ href, icon: Icon, label, hint }) => (
            <Link
              key={href}
              href={href}
              title={hint}
              aria-current={pathname === href ? "page" : undefined}
              className="flex h-11 flex-1 items-center justify-center gap-2 rounded-full bg-secondary text-sm font-semibold text-secondary-foreground transition-colors hover:bg-secondary/90 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:ring-offset-card"
            >
              <Icon className="h-4 w-4" aria-hidden="true" />
              {label}
            </Link>
          ))}
        </div>

        <nav aria-label="Main navigation" className="mt-4 shrink-0 space-y-1 rail-open:mt-5">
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

        <div className="mt-auto shrink-0 pt-4">
          <RailAccount isActive={/^\/(account|you|settings)(\/|$)/.test(pathname)} />
        </div>
      </div>

      {tip && (
        <span
          aria-hidden="true"
          style={{ top: tip.top, left: tip.left }}
          className="pointer-events-none fixed z-50 -translate-y-1/2 whitespace-nowrap rounded-full bg-foreground px-3 py-1.5 text-xs font-semibold text-background shadow-card rail-open:hidden"
        >
          {tip.text}
        </span>
      )}
    </aside>
  );
}

/**
 * Names for the thin rail's icons, on hover or keyboard focus. One for the
 * whole rail, placed against the window, because the panel scrolls inside
 * itself and would cut off anything that hangs out of it. Screen readers get
 * the names from the links themselves.
 */
function useTips() {
  const [tip, setTip] = React.useState<{ text: string; top: number; left: number } | null>(null);

  const show = (target: EventTarget) => {
    const el = (target as Element).closest<HTMLElement>("[data-tip]");
    if (!el?.dataset.tip) return setTip(null);
    const box = el.getBoundingClientRect();
    setTip({ text: el.dataset.tip, top: box.top + box.height / 2, left: box.right + 16 });
  };
  const hide = () => setTip(null);

  return {
    tip,
    handlers: {
      onPointerOver: (event: React.PointerEvent) => {
        if (event.pointerType === "mouse") show(event.target);
      },
      onPointerLeave: hide,
      onFocus: (event: React.FocusEvent) => {
        if (event.target.matches(":focus-visible")) show(event.target);
      },
      onBlur: hide,
      onClick: hide,
      onScrollCapture: hide,
      onKeyDown: (event: React.KeyboardEvent) => {
        if (event.key === "Escape") hide();
      },
    },
  };
}
