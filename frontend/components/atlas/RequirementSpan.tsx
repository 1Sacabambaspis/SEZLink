"use client";

import { X } from "lucide-react";
import { cn } from "@/lib/utils";
import type { MatchOutcome } from "@/lib/types";
import { OUTCOME_LABEL, StatusGlyph } from "@/components/signal/StatusMark";

export interface SpanItem {
  id: string | number;
  requirement: string;
  level?: "mandatory" | "preferred" | "optional";
  sourcePage?: number | null;
  smeEvidence: string;
  outcome: MatchOutcome;
  /** The engine's own wording for this outcome when it has a more specific one ("Met after review"). */
  outcomeLabel?: string | null;
  shortfall?: string | { required?: number; have?: number; short_by?: number; unit?: string } | null;
  reason?: string;
}

function formatShortfall(s: SpanItem["shortfall"]): string {
  if (!s) return "";
  if (typeof s === "string") return s;
  if (typeof s === "object" && typeof s.short_by === "number") {
    const unit = s.unit ? ` ${s.unit.replace("units/", "/")}` : "";
    return `−${s.short_by.toLocaleString("en-MY")}${unit}`;
  }
  return "";
}

/** The line between the two shores, in the colour and pattern of its one outcome. */
const LINE: Record<MatchOutcome, string> = {
  met: "border-success",
  declared: "border-declared border-dashed",
  needs_verification: "border-warning-bar border-dotted",
  manual_review: "border-warning-bar border-dotted",
  unknown: "border-line-3 border-dotted",
  gap: "border-danger border-dashed",
  not_applicable: "border-na/50",
};

const LEVEL: Record<string, string> = {
  mandatory: "bg-navy-900 text-paper",
  preferred: "border border-line-2 bg-surface text-ink-2",
  optional: "border border-line-2 bg-surface text-ink-3",
};

/**
 * One buyer requirement as a crossing over the strait: what the business has shown on one shore, the requirement
 * on the other, and the state of the span between them. Stacked on a phone, where three columns will not fit.
 */
export function SpanRow({ item, selected = false, onSelect }: { item: SpanItem; selected?: boolean; onSelect?: () => void }) {
  const isGap = item.outcome === "gap";
  const shortfall = formatShortfall(item.shortfall);
  const outcome = item.outcomeLabel || OUTCOME_LABEL[item.outcome] || item.outcome;

  const span = (
    <div className="flex items-center sm:px-1" aria-hidden="true">
      {isGap ? (
        <div className="flex w-full items-center gap-1.5">
          <span className="h-0 flex-1 border-t-2 border-danger" />
          <span className="inline-flex shrink-0 items-center gap-1 rounded-xs border border-danger/50 bg-surface px-1.5 py-0.5 font-mono text-xs font-medium text-danger">
            <X className="size-3" />
            {shortfall || "gap"}
          </span>
          <span className="h-0 flex-1 border-t-2 border-dashed border-danger/60" />
        </div>
      ) : (
        <div className="relative flex w-full items-center">
          <span className={cn("size-2.5 shrink-0 rounded-full border-2 bg-surface", LINE[item.outcome])} />
          <span className={cn("h-0 flex-1 border-t-2", LINE[item.outcome])} />
          <span className={cn("size-2.5 shrink-0 rounded-full border-2", LINE[item.outcome], item.outcome === "met" && "bg-success")} />
        </div>
      )}
    </div>
  );

  return (
    <button
      type="button"
      onClick={onSelect}
      aria-pressed={selected}
      className={cn(
        "grid w-full grid-cols-1 gap-x-5 gap-y-2 px-4 py-3 text-left outline-none transition-colors duration-150 focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-teal-500/50 sm:grid-cols-[minmax(0,1fr)_110px_minmax(0,1.1fr)] sm:items-center",
        selected ? "bg-teal-50 ring-1 ring-teal-300 ring-inset" : "hover:bg-canvas",
      )}
    >
      {/* The Johor shore: what the business has on record */}
      <div className="order-2 min-w-0 sm:order-1 sm:text-right">
        <div className="flex items-start gap-2 sm:justify-end">
          <StatusGlyph status={item.outcome} size="xs" className="mt-1.5 shrink-0 sm:order-2" />
          <span className="min-w-0 text-[13px] leading-snug text-ink-2">{item.smeEvidence}</span>
        </div>
        <p className="mt-0.5 text-xs font-medium text-ink-3 sm:text-right">{outcome}</p>
      </div>

      <div className="order-1 hidden sm:order-2 sm:block">{span}</div>

      {/* The buyer's shore: the requirement as the tender states it */}
      <div className="order-3 min-w-0">
        <div className="flex items-baseline justify-between gap-3">
          <span className="text-sm leading-snug font-semibold text-ink">{item.requirement}</span>
          {item.sourcePage ? <span className="tnum shrink-0 font-mono text-xs text-ink-3">p. {item.sourcePage}</span> : null}
        </div>
        <div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-ink-3">
          {item.level && <span className={cn("inline-flex rounded-xs px-1.5 py-px font-mono text-xs tracking-[0.04em] uppercase", LEVEL[item.level] || LEVEL.optional)}>{item.level}</span>}
          {item.reason && <span className="min-w-0 truncate">{item.reason}</span>}
        </div>
        <div className="mt-2 sm:hidden">{span}</div>
      </div>
    </button>
  );
}

export function SpanLegend({ className }: { className?: string }) {
  return (
    <ul className={cn("flex flex-wrap items-center gap-x-5 gap-y-1.5 text-xs text-ink-2", className)}>
      <li className="inline-flex items-center gap-2">
        <span aria-hidden="true" className="inline-block w-6 border-t-2 border-success" />
        Met with evidence
      </li>
      <li className="inline-flex items-center gap-2">
        <span aria-hidden="true" className="inline-block w-6 border-t-2 border-dashed border-declared" />
        Self-declared
      </li>
      <li className="inline-flex items-center gap-2">
        <span aria-hidden="true" className="inline-block w-6 border-t-2 border-dotted border-warning-bar" />
        Needs review
      </li>
      <li className="inline-flex items-center gap-2">
        <span aria-hidden="true" className="inline-block w-6 border-t-2 border-dotted border-line-3" />
        Missing evidence
      </li>
      <li className="inline-flex items-center gap-2">
        <span aria-hidden="true" className="inline-block w-6 border-t-2 border-dashed border-danger" />
        Not met
      </li>
    </ul>
  );
}
