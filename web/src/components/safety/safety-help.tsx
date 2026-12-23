import { NOT_A_SERVICE, SAFETY_RESOURCES } from "@/lib/safety";
import { cn } from "@/lib/utils";

/** The lines to turn to, and that Diadi isn't one of them. */
export function SafetyResources({
  className,
  itemClassName,
}: {
  className?: string;
  /** For a surface whose colour doesn't follow the theme. */
  itemClassName?: string;
}) {
  return (
    <div className={cn("space-y-2 text-sm leading-relaxed", className)}>
      <ul className="space-y-1">
        {SAFETY_RESOURCES.map((line) => (
          <li key={line} className={cn("rounded-xl bg-muted/60 px-4 py-2", itemClassName)}>
            {line}
          </li>
        ))}
      </ul>
      <p className="text-xs opacity-70">{NOT_A_SERVICE}</p>
    </div>
  );
}

/** A quiet, folded way to the same lines, there whether or not anything happened. */
export function SafetyFold() {
  return (
    <details className="text-sm text-muted-foreground">
      <summary className="min-h-11 cursor-pointer py-3 font-medium">If you don&apos;t feel safe</summary>
      <SafetyResources />
    </details>
  );
}
