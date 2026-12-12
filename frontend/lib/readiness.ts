import type { DimensionResult, OpportunitySummary } from "./types";

export function plural(n: number, word: string, pluralWord = `${word}s`): string {
  return n === 1 ? word : pluralWord;
}

/** "2 verified · 1 self-declared · 1 not in place": only the kinds that are present, each with its one word. */
export function countsText(counts: Partial<Record<string, number>>): string {
  const words = wordsOf();
  return words
    .filter(([key]) => (counts[key] ?? 0) > 0)
    .map(([key, word]) => `${counts[key]} ${plural(counts[key] ?? 0, "requirement")} ${word}`)
    .join(" · ");
}

/** The same counts where space is short: "4 self-declared · 9 to review · 1 not in place". */
export function countsShort(counts: Partial<Record<string, number>>): string {
  return wordsOf()
    .filter(([key]) => (counts[key] ?? 0) > 0)
    .map(([key, word]) => `${counts[key]} ${word}`)
    .join(" · ");
}

function wordsOf(): Array<[string, string]> {
  return [
    ["verified", "verified"],
    ["declared", "self-declared"],
    ["needs_verification", "to review"],
    ["missing", "no evidence yet"],
    ["absent", "not in place"],
  ];
}

export type DimensionStatus = { label: string; tone: "success" | "neutral" | "muted" | "danger" };

/**
 * How far a business dimension is evidenced, in words that each mean one thing. A dimension with nothing on file
 * has no evidence yet; that is not a shortcoming of the business, so it is never said in red. Red is kept for
 * practices the owner has recorded as not in place.
 */
export function dimensionStatus(dim: Pick<DimensionResult, "counts" | "applicable">): DimensionStatus {
  const c = counts(dim.counts);
  const total = dim.applicable || 0;
  if (!total) return { label: "Not applicable", tone: "muted" };
  if (c.absent > 0) return { label: `${c.absent} ${plural(c.absent, "practice")} not in place`, tone: "danger" };
  if (c.verified === total) return { label: "Fully evidenced", tone: "success" };
  if (c.verified / total >= 0.75) return { label: "Mostly evidenced", tone: "success" };
  if (c.verified > 0 || c.declared > 0 || c.needs_verification > 0) return { label: "Partly evidenced", tone: "neutral" };
  return { label: "No evidence yet", tone: "muted" };
}

function counts(c: Partial<Record<string, number>> | undefined | null) {
  return {
    verified: c?.verified ?? 0,
    declared: c?.declared ?? 0,
    needs_verification: c?.needs_verification ?? 0,
    missing: c?.missing ?? 0,
    absent: c?.absent ?? 0,
    not_applicable: c?.not_applicable ?? 0,
  };
}

export type Pathway = {
  kind: "alone" | "partners" | "gaps";
  label: string;
  detail: string;
  /** Neutral for a fact about the figures on record; success only where every mandatory requirement is met with evidence. */
  tone: "neutral" | "success";
  /** Where to go to move this opportunity forward. */
  href: string;
  action: string;
};

/**
 * What stands between the business and this opportunity, worked out from the figures on record: the monthly volume
 * against the capacity on file, and the mandatory requirements still open. It says what is on file, never whether a
 * bid would be accepted.
 */
export function opportunityPathway(opp: OpportunitySummary, capacity: number | null | undefined, capacityUnit: string | null | undefined): Pathway {
  const met = opp.match?.mandatory_met ?? 0;
  const total = opp.match?.mandatory_total ?? 0;
  const open = Math.max(0, total - met);
  const review = opp.match?.status === "review_required";
  const unit = (opp.capacity_unit || capacityUnit || "units/month").replace("/", " per ");
  const needsVolume = opp.required_capacity != null && capacity != null && opp.required_capacity > capacity;

  if (needsVolume) {
    return {
      kind: "partners",
      label: "Partner volume needed",
      detail: `Asks for ${opp.required_capacity?.toLocaleString("en-MY")} ${unit}; your business has ${(capacity ?? 0).toLocaleString("en-MY")} on file.`,
      tone: "neutral",
      href: `/consortium?opp=${opp.id}`,
      action: "Plan partners",
    };
  }
  if (open === 0) {
    return {
      kind: "alone",
      label: "Every mandatory requirement met",
      detail: `${met} of ${total} mandatory requirements are met with evidence.`,
      tone: "success",
      href: `/opportunities?selected=${opp.id}`,
      action: "View requirements",
    };
  }
  return {
    kind: "gaps",
    label: `${open} mandatory ${plural(open, "requirement")} open`,
    detail: `${met} of ${total} mandatory requirements met${review ? `; ${open === 1 ? "one needs" : `${open} need`} a person's review` : ""}.`,
    tone: "neutral",
    href: `/opportunities?selected=${opp.id}`,
    action: "Review requirements",
  };
}
