"use client";

import { useState } from "react";
import { ChevronDown } from "lucide-react";
import { cn } from "@/lib/utils";
import { toSourceRef } from "@/lib/api";
import type { CriterionResult, DimensionResult } from "@/lib/types";
import { Badge } from "@/components/signal/Badge";
import { Card } from "@/components/signal/Card";
import { EvidenceBar } from "@/components/signal/EvidenceBar";
import { StatusMark } from "@/components/signal/StatusMark";
import { Button } from "@/components/ui/button";
import { countsShort, dimensionStatus } from "@/lib/readiness";
import { SourceReference } from "./SourceReference";

type Record_ = NonNullable<CriterionResult["evidence"]>[number] & { document_id: number };

/** What "why this status" says when the service gave no reason of its own. */
function why(c: CriterionResult): string {
  if (c.reason || c.recommendation) return c.reason || c.recommendation || "";
  if (c.status === "missing") return "Nothing has been recorded for this requirement yet.";
  if (c.status === "verified") return "A document supports it, and a person confirmed that document.";
  return "The status was recorded by the business.";
}

/**
 * The readiness report by business dimension. Each dimension is a real button that opens its requirements, the
 * documents behind them and who confirmed each one; a requirement opens its own review.
 */
export function ReadinessDimensionTable({
  dimensions,
  criteria,
  defaultExpandedKey,
  onSelectCriterion,
}: {
  dimensions: DimensionResult[];
  criteria: CriterionResult[];
  defaultExpandedKey?: string | null;
  onSelectCriterion?: (criterion: CriterionResult) => void;
  compact?: boolean;
}) {
  const [expanded, setExpanded] = useState<string | null>(defaultExpandedKey ?? null);

  return (
    <Card className="divide-y divide-line overflow-hidden">
      {dimensions.map((dim) => {
        const isOpen = expanded === dim.key;
        return (
          <section key={dim.key} className={cn("p-0", isOpen && "bg-canvas/50")}>
            <h3 className="m-0">
              <button
                type="button"
                aria-expanded={isOpen}
                aria-controls={`dimension-${dim.key}-panel`}
                onClick={() => setExpanded(isOpen ? null : dim.key)}
                className="group flex w-full items-center gap-4 px-5 py-4 text-left outline-none transition-colors duration-150 hover:bg-teal-50/70 focus-visible:bg-teal-50/70 aria-expanded:bg-teal-50/40"
              >
                <span className="min-w-0 flex-1">
                  <span className="flex flex-wrap items-baseline gap-x-2.5 gap-y-0.5">
                    <span className="font-display text-base font-semibold text-ink">{dim.name}</span>
                    <span className="text-xs text-ink-3">{dim.weight}% of the score</span>
                  </span>
                  <EvidenceBar
                    size="sm"
                    total={dim.applicable}
                    animate={false}
                    className="mt-2.5"
                    segments={[
                      { value: dim.counts.verified, tone: "success", label: "verified" },
                      { value: dim.counts.declared, tone: "declared", label: "self-declared" },
                      { value: dim.counts.absent, tone: "danger", label: "not in place" },
                    ]}
                  />
                </span>
                <span className="hidden w-48 shrink-0 lg:block">
                  <span className={cn("block text-right text-[13px] font-medium", statusClass(dim))}>{dimensionStatus(dim).label}</span>
                  <span className="tnum mt-0.5 block text-right text-xs text-ink-3">{countsShort(dim.counts)}</span>
                </span>
                <span className="hidden w-28 shrink-0 sm:block lg:hidden">
                  <span className={cn("block text-right text-[13px] font-medium", statusClass(dim))}>{dimensionStatus(dim).label}</span>
                </span>
                <span className="tnum w-20 shrink-0 text-right text-sm text-ink">
                  <span className="font-display text-lg font-semibold">{dim.reported.toFixed(1)}</span>
                  <span className="text-ink-3"> / {dim.weight}</span>
                </span>
                <ChevronDown className="size-4 shrink-0 text-ink-3 transition-transform duration-200 ease-out group-aria-expanded:rotate-180" aria-hidden="true" />
              </button>
            </h3>

            {isOpen && (
              <div id={`dimension-${dim.key}-panel`} role="region" aria-label={dim.name} className="tab-panel border-t border-line px-4 py-4 sm:px-5">
                <ul className="space-y-2.5">
                  {criteria
                    .filter((c) => c.dimension === dim.key)
                    .map((c) => (
                      <RequirementRow key={c.code} criterion={c} onSelect={onSelectCriterion ? () => onSelectCriterion(c) : undefined} />
                    ))}
                </ul>
                <p className="mt-3 text-xs text-ink-3 lg:hidden">
                  {dimensionStatus(dim).label} · {countsShort(dim.counts)}
                </p>
              </div>
            )}
          </section>
        );
      })}
    </Card>
  );
}

function statusClass(dim: DimensionResult): string {
  return { success: "text-success", neutral: "text-ink-2", muted: "text-ink-3", danger: "text-danger" }[dimensionStatus(dim).tone];
}

function RequirementRow({ criterion: c, onSelect }: { criterion: CriterionResult; onSelect?: () => void }) {
  // Every record behind this requirement, with where it sits in its file and who confirmed it.
  const records = (c.evidence || []).filter((e): e is Record_ => Boolean(e?.document_id));
  return (
    <li id={c.code} data-criterion={c.code} data-status={c.status} className="rounded-md border border-line bg-surface p-4">
      <div className="flex flex-wrap items-start justify-between gap-x-5 gap-y-3">
        <div className="min-w-0 flex-1 space-y-1.5">
          <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1">
            <h4 className="text-sm font-semibold text-ink">{c.name}</h4>
            <StatusMark status={c.status} label={c.status_label} />
          </div>
          <p className="text-sm leading-relaxed text-ink-2">{c.description}</p>
          <p className="text-[13px] leading-relaxed text-ink-2">
            <span className="font-semibold text-ink">Why this status: </span>
            {why(c)}
          </p>
          <p className="tnum text-xs text-ink-3">
            Worth {c.points_possible} points · {c.demonstrated > 0 ? `${c.demonstrated.toFixed(1)} earned with documents` : "none earned with documents yet"}
            {c.declared > 0 && ` · ${c.declared.toFixed(1)} from your own statement`}
          </p>

          {records.length > 0 && (
            <ul className="space-y-1.5 pt-1">
              {records.map((r, i) => (
                <li key={r.id ?? i} className="flex flex-wrap items-center gap-2 text-xs text-ink-3">
                  <SourceReference source={toSourceRef(r)} showDocument />
                  {r.origin_label && <Badge tone={c.status === "verified" ? "success" : "neutral"}>{r.origin_label}</Badge>}
                  {r.verified_by && (
                    <span>
                      confirmed by {r.verified_by}
                      {r.verification_date ? ` on ${r.verification_date}` : ""}
                    </span>
                  )}
                </li>
              ))}
            </ul>
          )}
          {c.evidence_hint && records.length === 0 && (
            <p className="text-[13px] leading-relaxed text-ink-3">
              <span className="font-medium text-ink-2">What counts as evidence: </span>
              {c.evidence_hint}
            </p>
          )}
        </div>
        {onSelect && (
          <Button variant="secondary" size="sm" className="shrink-0" onClick={onSelect}>
            {c.status === "verified" ? "Review evidence" : "Add evidence or update"}
          </Button>
        )}
      </div>
    </li>
  );
}
