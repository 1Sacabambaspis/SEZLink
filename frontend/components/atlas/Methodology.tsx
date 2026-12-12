"use client";

import type { ReactNode } from "react";
import { ChevronDown, FlaskConical } from "lucide-react";
import { cn } from "@/lib/utils";

/**
 * Technical detail that most business owners do not need, kept out of the way until asked for. Used for how a file
 * was read, how search ranks passages, and how a partner plan was checked.
 */
export function Methodology({
  title = "Methodology",
  summary,
  children,
  className,
  defaultOpen = false,
}: {
  title?: string;
  summary?: ReactNode;
  children: ReactNode;
  className?: string;
  defaultOpen?: boolean;
}) {
  return (
    <details className={cn("group rounded-lg border border-line bg-surface", className)} open={defaultOpen || undefined}>
      <summary className="flex cursor-pointer list-none items-center gap-2.5 rounded-lg px-4 py-3 text-sm font-medium text-ink-2 transition-colors duration-150 hover:text-teal-700 focus-visible:outline-2 focus-visible:outline-offset-[-2px] focus-visible:outline-teal-500 [&::-webkit-details-marker]:hidden">
        <FlaskConical className="size-4 shrink-0 text-ink-3" aria-hidden="true" />
        <span className="min-w-0 flex-1">{title}</span>
        <ChevronDown className="size-4 shrink-0 text-ink-3 transition-transform duration-200 ease-out group-open:rotate-180" aria-hidden="true" />
      </summary>
      <div className="border-t border-line px-4 py-4">
        {summary && <p className="text-sm leading-relaxed text-ink-2">{summary}</p>}
        <div className={cn("space-y-2 text-[13px] leading-relaxed text-ink-2", summary && "mt-3")}>{children}</div>
      </div>
    </details>
  );
}

/** A row of "label: value" lines for the inside of a methodology view. */
export function FactList({ facts }: { facts: Array<[string, ReactNode]> }) {
  return (
    <dl className="grid gap-x-6 gap-y-1.5 sm:grid-cols-[minmax(0,0.7fr)_minmax(0,1.3fr)]">
      {facts.map(([label, value]) => (
        <div key={label} className="contents">
          <dt className="font-mono text-xs leading-5 text-ink-3">{label}</dt>
          <dd className="min-w-0 break-words text-[13px] leading-5 text-ink">{value}</dd>
        </div>
      ))}
    </dl>
  );
}
