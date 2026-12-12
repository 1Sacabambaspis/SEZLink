"use client";

import { cn } from "@/lib/utils";
import { formatNumber, formatRM } from "@/lib/api";
import type { ConsortiumPlan } from "@/lib/types";
import { Badge, type BadgeTone } from "@/components/signal/Badge";
import { Methodology } from "./Methodology";

/** Lead first, then partners: each business one colour, the same in the bar and in the table. */
const SEGMENT_BG = ["bg-navy-900", "bg-teal-600", "bg-declared", "bg-ink-2"];
const SEGMENT_DOT = ["bg-navy-900", "bg-teal-600", "bg-declared", "bg-ink-2"];

/** "units/month" becomes "units per month" in sentences; the table headings say "per month" once instead. */
function readable(unit: string): string {
  return unit.replace(/\s*\/\s*month$/, " per month").replace(/\s*\/\s*mo$/, " per month");
}

export function CapacityAllocationView({
  plan,
  unit,
  showMethodology = true,
  className,
}: {
  plan: ConsortiumPlan;
  unit?: string;
  showMethodology?: boolean;
  className?: string;
}) {
  const unitReadable = unit ? readable(unit) : "units per month";
  const monthly = /per month$/.test(unitReadable);
  const per = monthly ? " per month" : "";
  const totalAvailable = plan.total_available ?? plan.members.reduce((sum, m) => sum + (m.available || 0), 0);
  const unallocated = plan.unallocated_capacity ?? Math.max(0, totalAvailable - plan.total_capacity);
  const scaleMax = Math.max(plan.required, plan.total_capacity, 1);
  const lead = plan.members.find((m) => m.role === "lead") || plan.members[0];
  const partnerTotal = plan.members.filter((m) => m.role !== "lead").reduce((acc, m) => acc + m.allocated, 0);
  const verdict = plan.verdict || (plan.feasibility === "feasible" ? "complete" : "shortfall");
  const volumeMet = plan.feasibility === "feasible";

  const sentence =
    plan.plain_summary ||
    (volumeMet
      ? `This opportunity requires ${formatNumber(plan.required)} ${unitReadable}. ${lead?.name || "Your business"} contributes ${formatNumber(lead?.allocated || 0)} ${unitReadable} and selected partners contribute ${formatNumber(partnerTotal)} ${unitReadable}, meeting the volume.`
      : `This opportunity requires ${formatNumber(plan.required)} ${unitReadable}. The selected businesses currently reach ${formatNumber(plan.total_capacity)} ${unitReadable}, leaving a shortfall of ${formatNumber(plan.shortfall)} ${unitReadable}.`);

  const tone: BadgeTone = verdict === "complete" ? "success" : verdict === "shortfall" ? "danger" : "warning";

  return (
    <div className={cn("min-w-0 space-y-5", className)}>
      {/* Plain-language takeaway sentence */}
      <div className="space-y-2">
        <div className="flex flex-wrap items-center gap-2">
          <Badge tone={volumeMet ? "success" : "danger"}>{volumeMet ? "Volume target met" : "Volume short"}</Badge>
          {verdict === "requirements_open" && <Badge tone="warning">Mandatory requirements open</Badge>}
          {verdict === "incomplete" && <Badge tone="warning">Some rules not satisfied</Badge>}
          <span className={cn("text-xs", tone === "success" ? "text-success" : tone === "danger" ? "text-danger" : "text-warning")}>{plan.verdict_label || plan.feasibility_label}</span>
        </div>
        <p className="text-sm leading-relaxed text-ink">{sentence}</p>
      </div>

      {/* The figures the plan rests on */}
      <dl className="grid grid-cols-2 gap-px overflow-hidden rounded-md border border-line bg-line lg:grid-cols-4">
        <Figure label={`Volume required${per}`} value={formatNumber(plan.required)} sub={unitReadable} />
        <Figure
          label={`Combined contribution${per}`}
          value={formatNumber(plan.total_capacity)}
          sub={plan.headroom > 0 ? `${formatNumber(plan.headroom)} above the volume` : plan.shortfall > 0 ? `${formatNumber(plan.shortfall)} short` : unitReadable}
          tone={volumeMet ? "text-success" : "text-danger"}
        />
        <Figure label={`Spare capacity${per}`} value={formatNumber(unallocated)} sub="in the plan, not given a share" />
        <Figure label={monthly ? "Estimated cost per month" : "Estimated cost"} value={formatRM(plan.estimated_cost)} sub="from the unit costs on file" />
      </dl>

      {/* Each business's share of the volume, stacked to the tender's requirement */}
      <div className="space-y-2">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <p className="text-sm font-semibold text-ink">Capacity split</p>
          <p className="tnum font-mono text-xs text-ink-2">
            {formatNumber(plan.total_capacity)} of {formatNumber(plan.required)} {unitReadable}
          </p>
        </div>
        <div className="flex h-11 w-full overflow-hidden rounded-md border border-line bg-surface" role="img" aria-label={`Capacity split: ${plan.members.map((m) => `${m.name} ${formatNumber(m.allocated)} ${unitReadable}`).join("; ")}${plan.shortfall > 0 ? `; short by ${formatNumber(plan.shortfall)}` : ""}`}>
          {plan.members
            .filter((m) => m.allocated > 0)
            .map((m, idx) => {
              const pct = Math.min(100, (m.allocated / scaleMax) * 100);
              return (
                <div key={m.sme_id} className={cn("m-grow flex min-w-0 items-center overflow-hidden px-3 text-[13px] text-white", SEGMENT_BG[idx % SEGMENT_BG.length])} style={{ width: `${pct}%`, animationDelay: `${idx * 70}ms` }}>
                  <span className="truncate font-medium">
                    {m.name}
                    {m.role === "lead" ? " (you)" : ""}
                  </span>
                  <span className="tnum ml-2 shrink-0 font-mono text-xs">{formatNumber(m.allocated)}</span>
                </div>
              );
            })}
          {plan.shortfall > 0 && (
            <div className="flex shrink-0 items-center justify-center bg-danger-tint px-2.5 font-mono text-xs font-semibold whitespace-nowrap text-danger" style={{ width: `${(plan.shortfall / scaleMax) * 100}%` }}>
              Short by {formatNumber(plan.shortfall)}
            </div>
          )}
        </div>
      </div>

      {/* Partner breakdown table: the same numbers, business by business */}
      <div className="scroll-thin overflow-x-auto rounded-md border border-line">
        <table className="w-full border-collapse text-left text-[13px]">
          <thead>
            <tr className="border-b border-line bg-surface-2 font-mono text-xs text-ink-3">
              <th scope="col" className="py-2.5 pr-3 pl-4 font-medium">Business</th>
              <th scope="col" className="px-3 py-2.5 font-medium">Location</th>
              <th scope="col" className="px-3 py-2.5 text-right font-medium">Allocated{per}</th>
              <th scope="col" className="px-3 py-2.5 text-right font-medium">Available{per}</th>
              <th scope="col" className="px-3 py-2.5 text-right font-medium">Est. cost{monthly ? " per month" : ""}</th>
              <th scope="col" className="py-2.5 pr-4 pl-3 font-medium">Requirements covered</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-line">
            {plan.members.map((m, idx) => (
              <tr key={m.sme_id}>
                <td className="py-3 pr-3 pl-4">
                  <div className="flex items-center gap-2">
                    <span aria-hidden="true" className={cn("size-2.5 shrink-0 rounded-[3px]", m.allocated > 0 ? SEGMENT_DOT[idx % SEGMENT_DOT.length] : "bg-teal-200")} />
                    <span className="font-semibold text-ink">{m.name}</span>
                    {m.role === "lead" && <span className="rounded-xs bg-teal-50 px-1.5 py-px font-mono text-xs font-medium text-teal-800">Your business</span>}
                  </div>
                </td>
                <td className="px-3 py-3 text-ink-2 capitalize">{m.district.replace(/_/g, " ")}</td>
                <td className="tnum px-3 py-3 text-right whitespace-nowrap font-mono font-semibold text-ink">{formatNumber(m.allocated)}</td>
                <td className="tnum px-3 py-3 text-right whitespace-nowrap font-mono text-ink-3">{formatNumber(m.available)}</td>
                <td className="tnum px-3 py-3 text-right whitespace-nowrap font-mono text-ink">{formatRM(m.cost)}</td>
                <td className="py-3 pr-4 pl-3 text-ink-2">{m.closes.length > 0 ? m.closes.join("; ") : m.allocated > 0 ? "Adds volume only" : "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {showMethodology && (
        <Methodology
          title="How the plan is found"
          summary={`The plan is found by constraint optimisation (${plan.solver}), not by a language model. Each business is kept within the capacity on file, every capacity is counted in ${unitReadable}, and a mandatory requirement counts as covered only where a business in the plan meets it with evidence on file.`}
        >
          <p>{plan.unfulfilled.length > 0 ? "Requirements nobody in the plan meets with evidence are listed, never hidden. " : ""}Nothing here says any business has agreed to take part.</p>
        </Methodology>
      )}
    </div>
  );
}

function Figure({ label, value, sub, tone = "text-ink" }: { label: string; value: string; sub: string; tone?: string }) {
  return (
    <div className="bg-surface p-3.5">
      <dt className="text-xs text-ink-3">{label}</dt>
      <dd className={cn("tnum mt-1 font-display text-xl font-semibold", tone)}>{value}</dd>
      <dd className="text-xs leading-snug text-ink-3">{sub}</dd>
    </div>
  );
}
