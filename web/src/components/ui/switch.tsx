"use client"

import * as React from "react"
import * as SwitchPrimitives from "@radix-ui/react-switch"

import { cn } from "@/lib/utils"

/**
 * The switch's button is a 44x44 tap target on phones; the 44x24 track is
 * drawn by its ::before, and the negative margin keeps the row as tall as the
 * track alone. From md up it is the design's compact 44x24.
 */
const Switch = React.forwardRef<
  React.ElementRef<typeof SwitchPrimitives.Root>,
  React.ComponentPropsWithoutRef<typeof SwitchPrimitives.Root>
>(({ className, ...props }, ref) => (
  <SwitchPrimitives.Root
    className={cn(
      "peer relative -my-2.5 inline-flex h-11 w-11 shrink-0 cursor-pointer items-center px-0.5 focus-visible:outline-none disabled:cursor-not-allowed disabled:opacity-50 md:my-0 md:h-6",
      "before:absolute before:inset-x-0 before:top-1/2 before:h-6 before:-translate-y-1/2 before:rounded-full before:shadow-sm before:transition-colors data-[state=checked]:before:bg-primary data-[state=unchecked]:before:bg-input",
      "focus-visible:before:ring-2 focus-visible:before:ring-ring focus-visible:before:ring-offset-2 focus-visible:before:ring-offset-background",
      className
    )}
    {...props}
    ref={ref}
  >
    <SwitchPrimitives.Thumb
      className={cn(
        "pointer-events-none relative block h-5 w-5 rounded-full bg-background shadow-lg ring-0 transition-transform data-[state=checked]:translate-x-5 data-[state=unchecked]:translate-x-0"
      )}
    />
  </SwitchPrimitives.Root>
))
Switch.displayName = SwitchPrimitives.Root.displayName

export { Switch }
