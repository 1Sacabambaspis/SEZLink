"use client";

import type { ReactNode } from "react";
import { cn } from "@/lib/utils";

export type SegmentTone = "success" | "declared" | "warning" | "danger" | "teal" | "navy" | "steel" | "mist" | "na";

export interface EvidenceSegment {
  value: number;
  tone: SegmentTone;
  /** Named for the screen reader's summary of the bar. */
  label: string;
}

const FILL: Record<SegmentTone, string> = {
  success: "bg-success",
  declared: "bg-declared-soft",
  warning: "bg-warning-bar",
  danger: "bg-danger",
  teal: "bg-teal-500",
  navy: "bg-navy-900",
  steel: "bg-navy-500",
  mist: "bg-navy-300",
  na: "bg-na",
};

/* On the navy panels the same meanings in lighter steps, each at least 3:1 against the lighter track there. */
const DARK_FILL: Record<SegmentTone, string> = {
  success: "bg-[#4cc38a]",
  declared: "bg-[#7fa6d2]",
  warning: "bg-[#e0a83f]",
  danger: "bg-[#f2837a]",
  teal: "bg-[#5cb8ac]",
  navy: "bg-white/85",
  steel: "bg-[#7fa6d2]",
  mist: "bg-white/55",
  na: "bg-white/55",
};

const fillOf = (tone: SegmentTone, onDark: boolean) => (onDark ? DARK_FILL : FILL)[tone];

/**
 * The signature figure of the product: one stacked horizontal bar showing how a whole is made up, drawn at
 * every scale (a readiness score, a category, a tender's mandatory requirements, a consortium's capacity).
 * It draws once when its data arrives; under reduced motion it is simply there.
 */
export function EvidenceBar({
  segments,
  total,
  size = "md",
  animate = true,
  onDark = false,
  className,
  label,
}: {
  segments: EvidenceSegment[];
  /** The whole the segments add up to. Defaults to the sum of the segments. */
  total?: number;
  size?: "xs" | "sm" | "md" | "lg";
  animate?: boolean;
  onDark?: boolean;
  className?: string;
  /** The summary a screen reader reads; defaults to "label: value" per segment. */
  label?: string;
}) {
  const sum = segments.reduce((acc, s) => acc + Math.max(0, s.value), 0);
  const whole = Math.max(total ?? sum, sum, 0);
  const height = { xs: "h-1.5", sm: "h-2", md: "h-2.5", lg: "h-3.5" }[size];
  const text = label ?? segments.filter((s) => s.value > 0).map((s) => `${s.label}: ${s.value}`).join(", ");

  return (
    <div
      role="img"
      aria-label={text}
      className={cn("flex w-full overflow-hidden rounded-full", height, onDark ? "bg-white/12" : "bg-line", className)}
      data-slot="evidence-bar"
    >
      <div className={cn("flex h-full w-full", animate && "m-grow")}>
        {segments.map((s, i) => {
          if (s.value <= 0 || whole === 0) return null;
          return (
            <span
              key={`${s.tone}-${i}`}
              className={cn("h-full", fillOf(s.tone, onDark), i > 0 && (onDark ? "border-l border-navy-900/70" : "border-l border-white"))}
              style={{ width: `${(s.value / whole) * 100}%` }}
            />
          );
        })}
      </div>
    </div>
  );
}

/** One value against a maximum, with its figure: a match, a share of a volume. */
export function Meter({
  value,
  max = 100,
  tone = "teal",
  size = "md",
  animate = true,
  onDark = false,
  className,
  label,
}: {
  value: number;
  max?: number;
  tone?: SegmentTone;
  size?: "xs" | "sm" | "md";
  animate?: boolean;
  onDark?: boolean;
  className?: string;
  label: string;
}) {
  const pct = Math.max(0, Math.min(100, (value / max) * 100));
  const height = { xs: "h-1.5", sm: "h-2", md: "h-2.5" }[size];
  return (
    <div
      role="img"
      aria-label={`${label}: ${Math.round(pct)}%`}
      className={cn("w-full overflow-hidden rounded-full", height, onDark ? "bg-white/12" : "bg-line", className)}
    >
      <div className={cn("h-full", animate && "m-grow", fillOf(tone, onDark))} style={{ width: `${pct}%` }} />
    </div>
  );
}

/** A legend for a stacked bar: the colour, and the count beside its name. */
export function BarLegend({ items, onDark = false, className }: { items: Array<{ tone: SegmentTone; label: ReactNode }>; onDark?: boolean; className?: string }) {
  return (
    <ul className={cn("flex flex-wrap gap-x-5 gap-y-1.5 text-[13px]", onDark ? "text-on-dark-2" : "text-ink-2", className)}>
      {items.map((item, i) => (
        <li key={i} className="inline-flex items-center gap-2">
          <span aria-hidden="true" className={cn("size-2.5 shrink-0 rounded-[3px]", fillOf(item.tone, onDark))} />
          {item.label}
        </li>
      ))}
    </ul>
  );
}
