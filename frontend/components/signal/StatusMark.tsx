"use client";

import { cn } from "@/lib/utils";
import type { MatchOutcome, ReadinessStatus } from "@/lib/types";

export const READINESS_LABEL: Record<ReadinessStatus, string> = {
  verified: "Verified",
  declared: "Self-declared",
  needs_verification: "Needs review",
  missing: "Missing evidence",
  absent: "Not in place",
  not_applicable: "Not applicable",
};

export const OUTCOME_LABEL: Record<MatchOutcome, string> = {
  met: "Met with evidence",
  declared: "Self-declared",
  needs_verification: "Needs review",
  gap: "Not met",
  unknown: "Missing evidence",
  manual_review: "Needs review",
  not_applicable: "Not applicable",
};

type Status = ReadinessStatus | MatchOutcome;

/** One meaning per state, on every screen: green only for met with confirmed evidence; missing evidence is neutral, never red. */
const TONE: Record<Status, string> = {
  verified: "text-success",
  met: "text-success",
  declared: "text-declared",
  needs_verification: "text-warning",
  manual_review: "text-warning",
  missing: "text-ink-3",
  unknown: "text-ink-3",
  absent: "text-danger",
  gap: "text-danger",
  not_applicable: "text-na",
};

/**
 * The shape carries the state as well as the colour:
 * filled square = verified; framed pale square = self-declared; half-filled square = awaiting a person's review;
 * hollow circle = no evidence yet (deliberately not an empty box, which would read as a box waiting to be ticked);
 * crossed square = not met; ruled square = not applicable.
 */
export function StatusGlyph({ status, size = "sm", className }: { status: Status; size?: "xs" | "sm" | "md"; className?: string }) {
  const dim = size === "xs" ? "size-2.5" : size === "md" ? "size-4" : "size-3";
  const base = cn(dim, "inline-block shrink-0", className);

  if (status === "verified" || status === "met") {
    return <span aria-hidden="true" className={cn(base, "rounded-[3px] bg-success")} />;
  }
  if (status === "declared") {
    return <span aria-hidden="true" className={cn(base, "glyph-declared rounded-[3px]")} />;
  }
  if (status === "needs_verification" || status === "manual_review") {
    return <span aria-hidden="true" className={cn(base, "glyph-review rounded-[3px]")} />;
  }
  if (status === "absent" || status === "gap") {
    return (
      <span
        aria-hidden="true"
        className={cn(base, "inline-flex items-center justify-center rounded-[3px] border-[1.5px] border-danger bg-danger/10 text-danger")}
      >
        <svg viewBox="0 0 10 10" className="size-2" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round">
          <path d="M2.6 2.6L7.4 7.4M7.4 2.6L2.6 7.4" />
        </svg>
      </span>
    );
  }
  if (status === "not_applicable") {
    return (
      <span
        aria-hidden="true"
        className={cn(base, "inline-flex items-center justify-center rounded-[3px] border-[1.5px] border-na/60 bg-na/10 text-na")}
      >
        <span className="h-[1.5px] w-1.5 rounded-full bg-current" />
      </span>
    );
  }
  // missing / unknown
  return <span aria-hidden="true" className={cn(base, "rounded-full border-[1.5px] border-ink-3 bg-surface")} />;
}

/** The glyph and its word, in the colour of its one meaning. */
export function StatusMark({
  status,
  label,
  className,
  size = "sm",
}: {
  status: Status;
  label?: string;
  className?: string;
  size?: "xs" | "sm";
}) {
  const text =
    label ||
    (status in READINESS_LABEL && !["met", "gap", "unknown"].includes(status)
      ? READINESS_LABEL[status as ReadinessStatus]
      : OUTCOME_LABEL[status as MatchOutcome]) ||
    status;

  return (
    <span className={cn("inline-flex items-center gap-1.5 text-[13px] font-medium whitespace-nowrap", TONE[status], className)}>
      <StatusGlyph status={status} size={size === "xs" ? "xs" : "sm"} />
      <span>{text}</span>
    </span>
  );
}

/** The five states a requirement can be in, each with one meaning. Shown wherever a status appears, so no reader has to guess. */
export const STATUS_MEANING: Array<{ status: ReadinessStatus | MatchOutcome; label: string; meaning: string }> = [
  { status: "verified", label: "Verified", meaning: "A document supports it, and a person confirmed that document." },
  { status: "declared", label: "Self-declared", meaning: "Stated by the business. No document has been confirmed yet." },
  { status: "needs_verification", label: "Needs review", meaning: "A document is on file but has not been checked." },
  { status: "missing", label: "Missing evidence", meaning: "Nothing is on file yet. That is not a missing capability." },
  { status: "absent", label: "Not in place", meaning: "The business recorded that it does not have this practice." },
];

/** For buyer requirements, where the same states are worded from the tender's side. */
const MATCH_WORDING: Partial<Record<MatchOutcome, { label: string; meaning: string }>> = {
  met: { label: "Met with evidence", meaning: "The business's confirmed records satisfy this requirement." },
  gap: { label: "Not met", meaning: "A check found the business does not satisfy this requirement." },
  manual_review: { label: "Needs review", meaning: "No rule can decide this one. A person has to read the source and decide." },
  unknown: { label: "Missing evidence", meaning: "Nothing is on file yet. That is not a missing capability." },
};

/** The key to the status marks: each glyph with its word and what it means. */
export function StatusKey({ match = false, className }: { match?: boolean; className?: string }) {
  const items = match
    ? (["met", "declared", "manual_review", "unknown", "gap"] as MatchOutcome[]).map((status) => ({ status, ...(MATCH_WORDING[status] as { label: string; meaning: string }) }))
    : STATUS_MEANING;
  return (
    <dl className={cn("grid gap-x-6 gap-y-3 text-[13px] sm:grid-cols-2 xl:grid-cols-5", className)}>
      {items.map((item) => (
        <div key={item.status} className="min-w-0">
          <dt className={cn("flex items-center gap-2 font-medium", TONE[item.status])}>
            <StatusGlyph status={item.status} />
            {item.label}
          </dt>
          <dd className="mt-1 leading-snug text-ink-3">{item.meaning}</dd>
        </div>
      ))}
    </dl>
  );
}
