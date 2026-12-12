"use client";

import type { ReactNode } from "react";
import { cn } from "@/lib/utils";

export interface SegmentedOption<T extends string> {
  value: T;
  label: string;
  count?: number;
}

/**
 * A tab set drawn as one segmented control: the choice is visible at once, and the selected tab is a white key
 * on a grey track. Tabs keep their tab role so keyboard and assistive technology see tabs, not buttons.
 */
export function Segmented<T extends string>({
  value,
  options,
  onChange,
  label,
  size = "md",
  className,
  panelId,
}: {
  value: T;
  options: Array<SegmentedOption<T>>;
  onChange: (next: T) => void;
  /** Names the group: "Document workspace", "Partner workspace". */
  label: string;
  size?: "sm" | "md";
  className?: string;
  panelId?: string;
}) {
  return (
    <div
      role="tablist"
      aria-label={label}
      className={cn("inline-flex max-w-full items-center gap-0.5 rounded-md border border-line bg-surface-2 p-0.5", className)}
    >
      {options.map((option) => {
        const selected = option.value === value;
        return (
          <button
            key={option.value}
            type="button"
            role="tab"
            aria-selected={selected}
            aria-controls={panelId}
            tabIndex={selected ? 0 : -1}
            onClick={() => onChange(option.value)}
            onKeyDown={(event) => {
              const index = options.findIndex((o) => o.value === value);
              const last = options.length - 1;
              const next =
                event.key === "ArrowRight" ? Math.min(last, index + 1) : event.key === "ArrowLeft" ? Math.max(0, index - 1) : event.key === "Home" ? 0 : event.key === "End" ? last : null;
              if (next === null) return;
              event.preventDefault();
              const target = options[next];
              onChange(target.value);
              event.currentTarget.parentElement?.querySelectorAll<HTMLButtonElement>("[role='tab']")[next]?.focus();
            }}
            className={cn(
              "inline-flex items-center gap-2 rounded-xs font-medium whitespace-nowrap transition-[background-color,color,box-shadow] duration-150 ease-out focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-teal-500",
              size === "sm" ? "h-7 px-2.5 text-[13px]" : "h-8 px-3.5 text-sm",
              selected ? "bg-surface text-ink shadow-xs" : "text-ink-3 hover:text-ink",
            )}
          >
            {option.label}
            {option.count !== undefined && (
              <span className={cn("tnum font-mono text-xs", selected ? "text-teal-700" : "text-ink-4")}>{option.count}</span>
            )}
          </button>
        );
      })}
    </div>
  );
}

export function TabPanel({ id, className, children }: { id?: string; className?: string; children: ReactNode }) {
  return (
    <div role="tabpanel" id={id} className={cn("tab-panel", className)}>
      {children}
    </div>
  );
}
