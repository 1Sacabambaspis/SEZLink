import type { ReactNode } from "react";
import { cn } from "@/lib/utils";

export type BadgeTone =
  | "neutral"
  | "outline"
  | "teal"
  | "mint"
  | "success"
  | "declared"
  | "warning"
  | "danger"
  | "na"
  | "dark"
  | "on-dark";

const TONES: Record<BadgeTone, string> = {
  neutral: "bg-surface-2 text-ink-2",
  outline: "border border-line-2 bg-transparent text-ink-2",
  teal: "bg-teal-50 text-teal-800",
  mint: "bg-teal-100 text-teal-900",
  success: "bg-success-tint text-success",
  declared: "bg-declared-tint text-declared",
  warning: "bg-warning-tint text-warning",
  danger: "bg-danger-tint text-danger",
  na: "bg-na-tint text-na",
  dark: "bg-navy-900 text-paper",
  "on-dark": "border border-white/15 bg-white/[0.06] text-paper",
};

/** A short label with a tinted ground: a document type, a tender level, a verification state. Always says its meaning in words. */
export function Badge({
  tone = "neutral",
  mono = false,
  className,
  children,
}: {
  tone?: BadgeTone;
  /** For codes and levels set in the mono face (OPP-0042, MANDATORY). */
  mono?: boolean;
  className?: string;
  children: ReactNode;
}) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 rounded-xs px-2 py-0.5 text-xs font-medium leading-5 whitespace-nowrap",
        mono && "font-mono text-xs uppercase tracking-[0.04em]",
        TONES[tone],
        className,
      )}
    >
      {children}
    </span>
  );
}
