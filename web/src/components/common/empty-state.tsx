"use client";

import * as React from "react";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import Link from "next/link";

interface EmptyStateProps {
  icon?: React.ReactNode;
  title: string;
  description?: string;
  action?: {
    label: string;
    href?: string;
    onClick?: () => void;
  };
  /** A quieter way out, under the main one: a link, not a second button. */
  secondaryAction?: { label: string; href: string };
  className?: string;
}

/**
 * EmptyState displays a friendly placeholder when no content is available.
 * Used throughout the app for empty lists, no search results, etc.
 */
export function EmptyState({
  icon,
  title,
  description,
  action,
  secondaryAction,
  className,
}: EmptyStateProps) {
  return (
    <div
      className={cn(
        "flex flex-col items-center justify-center py-12 px-4 text-center",
        className
      )}
    >
      {icon && (
        <div className="mb-4 text-muted-foreground">
          {icon}
        </div>
      )}
      <h3 className={cn("font-serif text-xl font-semibold text-foreground", description ? "mb-2" : "mb-6")}>
        {title}
      </h3>
      {description && (
        <p className="text-muted-foreground text-sm max-w-sm mb-6">
          {description}
        </p>
      )}
      {action && (
        action.href ? (
          <Button asChild>
            <Link href={action.href}>{action.label}</Link>
          </Button>
        ) : (
          <Button onClick={action.onClick}>{action.label}</Button>
        )
      )}
      {secondaryAction && (
        <Link
          href={secondaryAction.href}
          className="mt-2 inline-flex min-h-11 items-center text-sm font-semibold text-secondary hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          {secondaryAction.label}
        </Link>
      )}
    </div>
  );
}
