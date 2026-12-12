"use client";

import { formatNumber } from "@/lib/api";
import { cn } from "@/lib/utils";
import type { ConsortiumPlan } from "@/lib/types";

function cleanLabel(text: string, max: number): string {
  if (text.length <= max) return text;
  const cut = text.slice(0, max - 1);
  const space = cut.lastIndexOf(" ");
  return (space > max * 0.55 ? cut.slice(0, space) : cut) + "…";
}

const C = {
  lead: "#2d8278",
  leadSub: "#d8f0ea",
  card: "#ffffff",
  cardStroke: "#9fd3c9",
  name: "#1c2b3a",
  meta: "#1f625c",
  sub: "#53657b",
  edge: "#5cb8ac",
  guide: "rgba(255,255,255,0.22)",
  onTarget: "rgba(255,255,255,0.88)",
};

/**
 * The plan as one picture: your business on the left, each partner with what it adds, and the tender on the right,
 * green when the plan reaches its volume and red when it falls short. Everything drawn comes from the solver's plan.
 * Where the picture would be too small to read (a phone), the same plan is a list.
 */
export function ConsortiumNetwork({
  plan,
  opportunityCode,
  opportunityTitle,
  unit = "units/month",
  onSelectMember,
}: {
  plan: ConsortiumPlan;
  opportunityCode: string;
  opportunityTitle: string;
  unit?: string;
  onSelectMember?: (smeId: number) => void;
}) {
  const lead = plan.members.find((m) => m.role === "lead") || plan.members[0];
  const partners = plan.members.filter((m) => m.sme_id !== lead?.sme_id);
  // "units/month" is shortened to "units/mo" inside the diagram; a unit without a period is shown as it is.
  const unitShort = /\/month$/i.test(unit) ? `${unit.replace(/\/month$/i, "")}/mo` : unit;
  const met = plan.feasibility === "feasible";
  const target = met ? "#14713a" : "#b3261e";

  const height = Math.max(210, partners.length * 104 + 48);
  const midY = height / 2;
  const contributes = (p: ConsortiumPlan["members"][number]) =>
    p.allocated > 0 ? `+${formatNumber(p.allocated)} ${unitShort}` : p.closes.length > 0 ? `Closes ${p.closes.length} requirement${p.closes.length > 1 ? "s" : ""}` : "In the plan";

  return (
    <div className="panel-dark overflow-hidden rounded-lg" data-testid="consortium-network">
      <div className="flex flex-wrap items-baseline justify-between gap-x-6 gap-y-1 px-5 pt-4 pb-1">
        <h3 className="font-display text-base font-semibold text-white">Who supplies what in this plan</h3>
        <p className="text-xs text-on-dark-3">Each business with the volume or the requirements it adds. The solver&apos;s own allocation.</p>
      </div>

      {/* The picture, where it has room to be read. It is drawn as narrow as 680px, so nothing in it is set below 13.5 units. */}
      <div className="hidden px-4 pt-1 pb-4 md:block">
        <svg
          viewBox={`0 0 760 ${height}`}
          role="img"
          aria-label={`Diagram of how ${lead?.name ?? "your business"} and ${partners.length} partner ${partners.length === 1 ? "business" : "businesses"} combine for ${opportunityCode}: the tender asks for ${formatNumber(plan.required)} ${unit}, the plan supplies ${formatNumber(plan.total_capacity)} ${unit}.`}
          className="block h-auto w-full"
        >
          <line x1="216" y1={midY} x2="548" y2={midY} stroke={C.guide} strokeWidth="1.2" strokeDasharray="4 5" />

          {partners.map((p, idx) => {
            const py = partners.length === 1 ? midY : 60 + (idx * (height - 120)) / Math.max(1, partners.length - 1);
            return (
              <g key={p.sme_id} onClick={() => onSelectMember?.(p.sme_id)} className={onSelectMember ? "cursor-pointer" : undefined}>
                <path d={`M216,${midY} C246,${midY} 226,${py} 256,${py}`} fill="none" stroke={C.edge} strokeWidth="2.4" />
                <path d={`M514,${py} C540,${py} 524,${midY} 548,${midY}`} fill="none" stroke={C.edge} strokeWidth="2.4" />
                <rect x="256" y={py - 38} width="258" height="76" rx="10" fill={C.card} stroke={C.cardStroke} strokeWidth="1.4" />
                <text x="274" y={py - 12} fontSize="15.5" fontWeight="600" fill={C.name} fontFamily="var(--font-sans)">
                  {cleanLabel(p.name, 27)}
                </text>
                <text x="274" y={py + 8} fontSize="13.5" fontWeight="600" fill={C.meta} fontFamily="var(--font-mono)">
                  {contributes(p)}
                </text>
                <text x="274" y={py + 27} fontSize="13.5" fill={C.sub} fontFamily="var(--font-sans)">
                  {p.closes.length > 0 ? `Adds: ${cleanLabel(p.closes[0], 30)}` : `${p.district.replace(/_/g, " ")} · ${formatNumber(p.available)} ${unitShort} on file`}
                </text>
              </g>
            );
          })}

          {lead && (
            <g>
              <rect x="12" y={midY - 44} width="204" height="88" rx="12" fill={C.lead} />
              <text x="26" y={midY - 17} fontSize="13.5" fontWeight="600" letterSpacing="0.02em" fill={C.leadSub} fontFamily="var(--font-mono)">
                YOUR BUSINESS
              </text>
              <text x="26" y={midY + 5} fontSize="16" fontWeight="700" fill="#ffffff" fontFamily="var(--font-display)">
                {cleanLabel(lead.name, 18)}
              </text>
              <text x="26" y={midY + 28} fontSize="13.5" fill={C.leadSub} fontFamily="var(--font-mono)">
                {formatNumber(lead.allocated)} {unitShort}
              </text>
            </g>
          )}

          {partners.length === 0 && <line x1="216" y1={midY} x2="548" y2={midY} stroke={C.edge} strokeWidth="3" />}

          <g>
            <rect x="548" y={midY - 44} width="212" height="88" rx="12" fill={target} />
            <text x="566" y={midY - 17} fontSize="13.5" fontWeight="600" letterSpacing="0.02em" fill={C.onTarget} fontFamily="var(--font-mono)">
              {opportunityCode} · {met ? "VOLUME MET" : "VOLUME SHORT"}
            </text>
            <text x="566" y={midY + 5} fontSize="14" fontWeight="600" fill="#ffffff" fontFamily="var(--font-sans)">
              {cleanLabel(opportunityTitle, 25)}
            </text>
            <text x="566" y={midY + 28} fontSize="13.5" fill="#ffffff" fontFamily="var(--font-mono)">
              {formatNumber(plan.required)} {unitShort}
            </text>
          </g>
        </svg>
      </div>

      {/* The same plan as a list, where the picture would be too small to read */}
      <ul className="space-y-2 px-4 pt-1 pb-4 md:hidden" aria-label="Who supplies what in this plan">
        {lead && (
          <li className="rounded-md bg-teal-600 px-3.5 py-2.5 text-white">
            <p className="font-mono text-xs text-teal-100">Your business</p>
            <p className="text-sm font-semibold">{lead.name}</p>
            <p className="tnum font-mono text-[13px] text-teal-100">{formatNumber(lead.allocated)} {unitShort}</p>
          </li>
        )}
        {partners.map((p) => (
          <li key={p.sme_id} className="rounded-md bg-surface px-3.5 py-2.5">
            <p className="text-sm font-semibold text-ink">{p.name}</p>
            <p className="tnum font-mono text-[13px] font-medium text-teal-700">{contributes(p)}</p>
          </li>
        ))}
        <li className={cn("rounded-md px-3.5 py-2.5 text-white", met ? "bg-success" : "bg-danger")}>
          <p className="font-mono text-xs text-white/85">
            {opportunityCode} · {met ? "Volume met" : "Volume short"}
          </p>
          <p className="text-sm font-semibold">{opportunityTitle}</p>
          <p className="tnum font-mono text-[13px] text-white/90">asks for {formatNumber(plan.required)} {unitShort}</p>
        </li>
      </ul>
    </div>
  );
}
