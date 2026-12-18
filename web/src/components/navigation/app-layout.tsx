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
 * - Fixed bottom navigation bar: Home, Write and Call in the centre, and the rest
 * - Content takes full width with padding at bottom for nav bar
 *
 * On desktop (>= md breakpoint):
 * - Side rail on the left that stays in place while the page scrolls
 * - Labels under the icons, or beside them from the "rail" breakpoint
 *
 * Accessibility:
 * - Skip link for keyboard navigation (visible on focus)
 * - Main content has id="main-content" for skip link target
 * - Proper landmark roles via semantic HTML
 */
export function AppLayout({ children, className }: AppLayoutProps) {
  // The live room is focus mode on a phone: its own controls sit at the
  // bottom, so the app's bottom bar steps aside. The rail turns dark with it.
  const pathname = usePathname() ?? "";
  const focus = /^\/talks\/[^/]+\/live/.test(pathname);

  return (
    <div className={cn("flex min-h-screen bg-background", focus && "max-md:min-h-[100dvh] md:bg-[#0e1012]")}>
      {/* Skip link for keyboard navigation */}
      <SkipLink />

      {/* Desktop side rail - hidden on mobile */}
      <SideRail className={focus ? "dark" : undefined} />

      {/* Main content area */}
      <main
        id="main-content"
        tabIndex={-1}
        className={cn(
          // min-w-0: a wide child can't stretch the page past the screen
          "flex-1 min-w-0",
          // Add bottom padding on mobile to account for fixed nav bar
          focus ? "pb-0" : "pb-[calc(5.5rem+env(safe-area-inset-bottom))] md:pb-0",
          // Focus outline for skip link target
          "focus:outline-none",
          className
        )}
      >
        {children}
      </main>

      {/* Mobile bottom nav - hidden on desktop */}
      {!focus && <MobileNav />}
    </div>
  );
}
