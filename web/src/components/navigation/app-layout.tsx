"use client";

import * as React from "react";
import { usePathname } from "next/navigation";
import { cn } from "@/lib/utils";
import { SideRail } from "./side-rail";
import { MobileNav } from "./mobile-nav";
import { SkipLink } from "@/components/ui/skip-link";

interface AppLayoutProps {
  children: React.ReactNode;
  className?: string;
}

/**
 * AppLayout provides responsive navigation for the Diadi application.
 *
 * On mobile (< md breakpoint):
 * - Fixed bottom navigation bar, with one button in the centre for a message or a call
 * - Content takes full width with padding at bottom for nav bar
 *
 * On desktop (>= md breakpoint):
 * - Side rail on the left that stays in place while the page scrolls
 * - A thin strip of icons, or open with names beside them: the window's width
 *   decides until you choose
 *
 * Accessibility:
 * - Skip link for keyboard navigation (visible on focus)
 * - Main content has id="main-content" for skip link target
 * - Proper landmark roles via semantic HTML
 */
export function AppLayout({ children, className }: AppLayoutProps) {
  // The navigation stays in the live room (Kris, 2026-12-18), dark like the
  // room. On a phone the room's own controls are at the bottom too, so the two
  // stack: the room fills what's left above the bar.
  const pathname = usePathname() ?? "";
  const live = /^\/talks\/[^/]+\/live/.test(pathname);

  return (
    <div
      className={cn(
        "flex min-h-screen bg-background",
        live && "dark bg-[#0e1012] text-foreground max-md:h-[100dvh] max-md:min-h-0 max-md:flex-col",
      )}
    >
      {/* Skip link for keyboard navigation */}
      <SkipLink />

      {/* Desktop side rail - hidden on mobile */}
      <SideRail />

      {/* Main content area */}
      <main
        id="main-content"
        tabIndex={-1}
        className={cn(
          // min-w-0: a wide child can't stretch the page past the screen
          "flex-1 min-w-0",
          // Add bottom padding on mobile to account for fixed nav bar
          live ? "max-md:min-h-0 max-md:overflow-y-auto" : "pb-[calc(5.5rem+env(safe-area-inset-bottom))] md:pb-0",
          // Focus outline for skip link target
          "focus:outline-none",
          className
        )}
      >
        {children}
      </main>

      {/* Mobile bottom nav - hidden on desktop */}
      <MobileNav docked={live} />
    </div>
  );
}
