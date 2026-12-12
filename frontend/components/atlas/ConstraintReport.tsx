"use client";

import { Check, Minus, ShieldCheck, X } from "lucide-react";
import { cn } from "@/lib/utils";
import type { ConsortiumPlan, PlanConstraint } from "@/lib/types";
import type { BadgeTone } from "@/components/signal/Badge";
import { Card } from "@/components/signal/Card";
import { FactList, Methodology } from "./Methodology";

const VERDICT: Record<string, { tone: BadgeTone }> = {
  complete: { tone: "success" },
  requirements_open: { tone: "warning" },
  incomplete: { tone: "warning" },
  shortfall: { tone: "danger" },
};

const GROUPS: Array<{ title: string; test: (code: string) => boolean; note: string }> = [
  { title: "Volume and membership", test: (c) => ["lead_included", "capacity_target", "member_limit", "share_cap"].includes(c), note: "Set by the tender and by you." },
  { title: "Each business stays within its capacity", test: (c) => c.startsWith("capacity:"), note: "Checked against the capacity on file." },
  { title: "Mandatory requirements", test: (c) => c.startsWith("mandatory:"), note: "Met with evidence on file, by your business or a partner." },
  { title: "Your choices", test: (c) => c.startsWith("forced:") || c === "user_exclusions", note: "The partners you asked to include or leave out." },
];

function Row({ item }: { item: PlanConstraint }) {
  const status = item.status;
  return (
    <li
      className={cn("grid grid-cols-[18px_minmax(0,1fr)] gap-x-2.5 gap-y-0.5 px-4 py-2.5 text-[13px]", status === "unmet" && "bg-danger-tint")}
      data-constraint={item.code}
      data-status={status}
    >
      <span className="mt-0.5 flex h-4 w-4 items-center justify-center" aria-hidden="true">
        {status === "satisfied" && <Check className="size-4 text-success" />}
        {status === "unmet" && <X className="size-4 text-danger" />}
        {status === "not_applicable" && <Minus className="size-4 text-ink-4" />}
      </span>
      <div className="min-w-0">
        <p className={cn("font-semibold leading-snug", status === "unmet" ? "text-danger" : status === "not_applicable" ? "text-ink-3" : "text-ink")}>
          {item.label}
          <span className="sr-only">{status === "satisfied" ? " (satisfied)" : status === "unmet" ? " (not met)" : " (does not apply)"}</span>
        </p>
        <p className="leading-relaxed text-ink-2">{item.detail}</p>
      </div>
    </li>
  );
}

/**
 * What the solver actually decided about one plan: its verdict, the solver's own result, and one line per rule
 * saying whether this plan satisfies it. The text comes from the optimisation report; nothing here is worded by
 * the interface.
 */
export function ConstraintReport({ plan, className, defaultOpen = false }: { plan: ConsortiumPlan; className?: string; defaultOpen?: boolean }) {
  const verdict = plan.verdict || (plan.feasibility === "feasible" ? "complete" : "shortfall");
  const tone = VERDICT[verdict] || VERDICT.incomplete;
  const summary = plan.constraints_summary;
  const constraints = plan.constraints || [];
  const grouped = GROUPS.map((g) => ({ ...g, items: constraints.filter((c) => g.test(c.code)) })).filter((g) => g.items.length > 0);
  const unlisted = constraints.filter((c) => !GROUPS.some((g) => g.test(c.code)));
  const wall = typeof plan.solver_wall_time_ms === "number" ? `${plan.solver_wall_time_ms < 1 ? plan.solver_wall_time_ms.toFixed(3) : plan.solver_wall_time_ms.toFixed(1)} ms` : null;

  return (
    <Card className={cn("overflow-hidden", className)} aria-label="How this plan was checked" data-testid="constraint-report">
      <div className="space-y-1.5 border-b border-line px-4 py-4">
        <div className="flex flex-wrap items-center gap-2">
          <ShieldCheck className={cn("size-4", tone.tone === "success" ? "text-success" : tone.tone === "danger" ? "text-danger" : "text-warning")} aria-hidden="true" />
          <h3 className="font-display text-base font-semibold text-ink">Checked by the solver</h3>
        </div>
        <p className={cn("text-sm leading-snug font-semibold", tone.tone === "success" ? "text-success" : tone.tone === "danger" ? "text-danger" : "text-warning")} data-verdict={verdict}>
          {plan.verdict_label || plan.feasibility_label}
        </p>
        <p className="tnum text-[13px] text-ink-2">
          {summary ? `${summary.satisfied} of ${summary.satisfied + summary.unmet} rules satisfied${summary.unmet ? `, ${summary.unmet} not met` : ""}${summary.not_applicable ? `, ${summary.not_applicable} not applicable` : ""}.` : ""}
        </p>
        <p className="text-[13px] leading-relaxed text-ink-3">
          The solver&apos;s own result: <span className="font-mono font-semibold text-ink">{plan.solver_status}</span>
          {plan.solver_outcome ? ` — ${plan.solver_outcome}` : ""}
        </p>
      </div>

      {constraints.length > 0 ? (
        <div className="divide-y divide-line">
          {grouped.map((g) => (
            <div key={g.title}>
              <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-0.5 bg-canvas px-4 pt-3 pb-2">
                <h4 className="text-[13px] font-semibold text-ink">{g.title}</h4>
                <p className="text-xs text-ink-3">{g.note}</p>
              </div>
              <ul className="divide-y divide-line border-t border-line">
                {g.items.map((item) => (
                  <Row key={item.code} item={item} />
                ))}
              </ul>
            </div>
          ))}
          {unlisted.length > 0 && (
            <ul className="divide-y divide-line border-t border-line">
              {unlisted.map((item) => (
                <Row key={item.code} item={item} />
              ))}
            </ul>
          )}
        </div>
      ) : (
        <p className="px-4 py-4 text-sm text-ink-3">This plan was saved before rule-by-rule checks were recorded, so none can be shown for it. Run the planner again to get them.</p>
      )}

      <Methodology
        title="How this plan was checked"
        defaultOpen={defaultOpen}
        className="rounded-b-lg rounded-t-none border-0 border-t border-line"
        summary="Whether a plan is feasible is decided by the optimisation solver, never by a language model. Each line above was checked against the plan's own numbers after solving."
      >
        <FactList
          facts={[
            ["Solver", plan.solver],
            ["Solver result", `${plan.solver_status}${plan.solver_outcome ? `: ${plan.solver_outcome}` : ""}`],
            ["Time to solve", wall ?? "Not recorded"],
            [
              "Best-effort group",
              plan.feasibility === "shortfall"
                ? `No combination reaches the target. The group shown is the admissible one with the most capacity; the solver's result for that relaxed problem is ${plan.best_effort_status || "not recorded"}.`
                : "Not needed: the target was reached.",
            ],
            ["What the numbers rest on", "Each business's capacity and unit cost as recorded in its profile, and the requirements each business meets with evidence on file."],
            ["What this does not mean", "Nothing here says that any business has agreed to take part. Costs are estimates from the unit costs on file."],
          ]}
        />
      </Methodology>
    </Card>
  );
}
