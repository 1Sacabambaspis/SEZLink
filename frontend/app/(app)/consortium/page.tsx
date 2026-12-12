"use client";

import Link from "next/link";
import { Suspense, useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import { ArrowRight, BookmarkCheck, ChevronDown, RotateCcw, Search } from "lucide-react";
import { cn } from "@/lib/utils";
import { apiFetch, ApiError, formatNumber, formatRM, useApi } from "@/lib/api";
import { useSession } from "@/lib/session";
import type {
  CertificateHolders,
  ConsortiumCandidate,
  ConsortiumPlan,
  Contributors,
  GraphView,
  HowPath,
  OpportunitySummary,
  PartnersResponse,
  SystemCapabilities,
} from "@/lib/types";
import { CapacityAllocationView } from "@/components/atlas/CapacityAllocationView";
import { ConstraintReport } from "@/components/atlas/ConstraintReport";
import { ConsortiumNetwork } from "@/components/atlas/ConsortiumNetwork";
import { RelationshipMap } from "@/components/atlas/RelationshipMap";
import { Badge, type BadgeTone } from "@/components/signal/Badge";
import { Card, CardBody, CardHeader, CardTitle } from "@/components/signal/Card";
import { Notice, PageHeader, PageSkeleton, SectionHeading } from "@/components/signal/Layout";
import { Segmented } from "@/components/signal/Segmented";
import { Button } from "@/components/ui/button";
import { toast } from "sonner";

interface OppListResponse {
  items: OpportunitySummary[];
}

interface OptimizeResponse {
  opportunity: OpportunitySummary;
  lead: ConsortiumCandidate;
  candidates: ConsortiumCandidate[];
  mandatory_requirements: Array<{ id: number; name: string }>;
  result: {
    required: number;
    unit: string;
    max_members: number;
    plans: ConsortiumPlan[];
    open_requirements: Array<{ id: number | string; name: string }>;
    solver: string;
  };
}

type Verdict = "complete" | "requirements_open" | "incomplete" | "shortfall";

const VERDICT_LABEL: Record<Verdict, string> = {
  complete: "Every rule satisfied",
  requirements_open: "Requirements still open",
  incomplete: "Some rules not satisfied",
  shortfall: "Volume short",
};

const VERDICT_TONE: Record<Verdict, BadgeTone> = {
  complete: "success",
  requirements_open: "warning",
  incomplete: "warning",
  shortfall: "danger",
};

const RELATION_WORD: Record<string, string> = {
  HOLDS: "holds",
  HAS_CAPABILITY: "has",
  DOCUMENTS: "documents",
  MEETS: "meets",
  MEETS_AFTER_REVIEW: "meets after review",
  CAN_SUPPLY: "could supply",
};

/** The records behind a suggestion, in words: "holds ISO 13485 (verified); documents Batch or lot traceability (verified)". */
function howText(steps: HowPath[]): string {
  return steps.map((s) => `${RELATION_WORD[s.relation] || s.relation.toLowerCase()} ${s.node}${s.status ? ` (${s.status})` : ""}`).join("; ");
}

function stops(n: number): string {
  return n === 0 ? "in your district" : `${n} corridor ${n === 1 ? "stop" : "stops"} away`;
}

function spokenUnit(unit: string | null | undefined): string {
  return (unit || "units/month").replace("/", " per ");
}

function verdictOf(plan: ConsortiumPlan): Verdict {
  return (plan.verdict || (plan.feasibility === "feasible" ? "complete" : "shortfall")) as Verdict;
}

type Choice = "auto" | "include" | "exclude";

/* ------------------------------------------------------------------ plan a joint bid */

function PlannerTab({ oppId, canEdit, maxMembers, initialInclude }: { oppId: number; canEdit: boolean; maxMembers: number; initialInclude: number[] }) {
  const [includeIds, setIncludeIds] = useState<number[]>(initialInclude);
  const [excludeIds, setExcludeIds] = useState<number[]>([]);
  const [activeObjective, setActiveObjective] = useState("lowest_cost");
  const [saving, setSaving] = useState(false);
  // One optimisation per distinct question. A plan is kept with the question it answers, so it is never shown
  // under choices it was not calculated for, and an answer that arrives after the choices changed is ignored.
  const key = `${oppId}|${includeIds.join(",")}|${excludeIds.join(",")}|${maxMembers}`;
  const [answer, setAnswer] = useState<{ key: string; data: OptimizeResponse } | null>(null);
  const [failure, setFailure] = useState<{ key: string; message: string } | null>(null);

  useEffect(() => {
    if (!oppId) return;
    let cancelled = false;
    apiFetch<OptimizeResponse>("/consortium/optimize", {
      method: "POST",
      body: JSON.stringify({ opportunity_id: oppId, include_ids: includeIds, exclude_ids: excludeIds, max_members: maxMembers }),
    }).then(
      (data) => {
        if (!cancelled) setAnswer({ key, data });
      },
      (err: unknown) => {
        if (!cancelled) setFailure({ key, message: err instanceof ApiError ? err.message : "A partner plan could not be calculated." });
      },
    );
    return () => {
      cancelled = true;
    };
  }, [key, oppId, includeIds, excludeIds, maxMembers]);

  const current = answer?.key === key ? answer.data : null;
  const failed = failure?.key === key ? failure.message : null;
  const solving = !current && !failed;
  // While recalculating, the previous plan for the same opportunity stays visible but dimmed.
  const sim = current ?? (answer && answer.data.opportunity.id === oppId ? answer.data : null);
  const activePlan = sim?.result.plans.find((p) => p.objective === activeObjective) ?? sim?.result.plans[0] ?? null;
  const unit = sim?.result.unit || "units/month";

  function setPartner(id: number, mode: Choice) {
    setIncludeIds((prev) => (mode === "include" ? [...prev.filter((x) => x !== id), id] : prev.filter((x) => x !== id)));
    setExcludeIds((prev) => (mode === "exclude" ? [...prev.filter((x) => x !== id), id] : prev.filter((x) => x !== id)));
  }

  async function save(plan: ConsortiumPlan) {
    if (!sim) return;
    setSaving(true);
    try {
      await apiFetch("/consortium/save", {
        method: "POST",
        body: JSON.stringify({ opportunity_id: sim.opportunity.id, lead_sme_id: sim.lead.id, objective: plan.objective, plan }),
      });
      toast.success("Partner plan saved. It appears in your reports with the solver's check beside it.");
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Could not save the plan");
    } finally {
      setSaving(false);
    }
  }

  if (!sim || !activePlan) {
    return (
      <Card className="p-10 text-center">
        {failed ? (
          <Notice tone="danger" role="alert" className="text-left">{failed}</Notice>
        ) : (
          <div role="status" aria-label="Calculating partner combinations">
            <span className="progress-line mx-auto block w-48" />
            <p className="mt-4 text-sm text-ink-2">Calculating partner combinations…</p>
          </div>
        )}
      </Card>
    );
  }

  const chosen = includeIds.length > 0 || excludeIds.length > 0;

  return (
    <div className={cn("space-y-6 transition-opacity duration-300", solving && "opacity-60")} aria-busy={solving}>
      <p className="text-[13px] text-ink-3" role="status">
        {solving ? "Recalculating with your choices. The plan shown is from the previous choices." : failed || `${sim.result.solver} checked these plans against every rule.`}
      </p>

      {/* One card per objective, each with the solver's own verdict */}
      <div className="grid gap-3 md:grid-cols-3" role="tablist" aria-label="Planning objectives">
        {sim.result.plans.map((p) => {
          const selected = p.objective === activePlan.objective;
          const verdict = verdictOf(p);
          return (
            <button
              key={p.objective}
              type="button"
              role="tab"
              aria-selected={selected}
              onClick={() => setActiveObjective(p.objective)}
              className={cn(
                "rounded-lg border p-4 text-left outline-none transition-[border-color,box-shadow,background-color] duration-150 focus-visible:ring-2 focus-visible:ring-teal-500/50",
                selected ? "border-teal-500 bg-teal-50 shadow-[inset_0_0_0_1px_var(--color-teal-500)]" : "border-line bg-surface hover:border-line-3 hover:shadow-xs",
              )}
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="text-[13px] font-semibold text-ink-2">{p.objective_label}</span>
                <Badge tone={VERDICT_TONE[verdict]}>{VERDICT_LABEL[verdict]}</Badge>
              </div>
              <span className="mt-2 block text-sm leading-relaxed text-ink">{p.summary}</span>
              <span className="tnum mt-2 block font-mono text-xs text-ink-3">
                {formatRM(p.estimated_cost)} per month · {formatNumber(p.total_capacity)} {spokenUnit(unit)} · {p.members.length} {p.members.length === 1 ? "business" : "businesses"}
              </span>
            </button>
          );
        })}
      </div>

      <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-3">
        <p className="text-sm leading-relaxed text-ink-2">
          Your business leads: <span className="font-semibold text-ink">{sim.lead.name}</span>, {formatNumber(sim.lead.capacity)} {spokenUnit(unit)} on file.
        </p>
        {canEdit && (
          <Button onClick={() => void save(activePlan)} disabled={saving || solving}>
            <BookmarkCheck className="size-4" aria-hidden="true" /> {saving ? "Saving…" : "Save this plan"}
          </Button>
        )}
      </div>

      {/* About 68 per cent the plan itself, 32 per cent the solver's check of it */}
      <div className="grid items-start gap-6 xl:grid-cols-12">
        <div className="min-w-0 space-y-6 xl:col-span-8">
          <ConsortiumNetwork plan={activePlan} opportunityCode={sim.opportunity.code} opportunityTitle={sim.opportunity.title} unit={unit} />

          <Card>
            <CardHeader className="pb-0">
              <CardTitle as="h2">Capacity split and cost</CardTitle>
            </CardHeader>
            <CardBody className="pt-4">
              <CapacityAllocationView plan={activePlan} unit={unit} showMethodology={false} />
              {canEdit && (
                <Button variant="tertiary" size="sm" asChild className="mt-4">
                  <Link href="/reports">
                    See saved plans in your reports <ArrowRight aria-hidden="true" />
                  </Link>
                </Button>
              )}
            </CardBody>
          </Card>

          {activePlan.unfulfilled.length > 0 && (
            <Notice tone="warning" role="note" title={`Mandatory requirements nobody in this plan meets with evidence (${activePlan.unfulfilled.length})`}>
              <p>No business in the plan has evidence on file for these. The plan reaches the volume, but a buyer would still find these requirements unmet. A business outside the plan, or evidence you upload, may close them.</p>
              <ul className="mt-2 list-disc space-y-1 pl-4">
                {activePlan.unfulfilled.map((u) => (
                  <li key={String(u.id)}>{u.name}</li>
                ))}
              </ul>
            </Notice>
          )}
        </div>

        <div className="min-w-0 xl:col-span-4">
          <ConstraintReport plan={activePlan} className="scroll-thin xl:sticky xl:top-[calc(var(--topbar-h)+1.25rem)] xl:max-h-[calc(100vh-var(--topbar-h)-2.5rem)] xl:overflow-y-auto" />
        </div>
      </div>

      {/* The businesses the solver may choose from, and the owner's say over each */}
      <Card className="overflow-hidden">
        <CardHeader className="pb-0">
          <CardTitle as="h2">Possible partners ({sim.candidates.length})</CardTitle>
          {chosen && (
            <Button
              variant="secondary"
              size="sm"
              onClick={() => {
                setIncludeIds([]);
                setExcludeIds([]);
              }}
            >
              <RotateCcw className="size-4" aria-hidden="true" /> Reset partner choices
            </Button>
          )}
        </CardHeader>
        <p className="px-5 pt-2 text-sm leading-relaxed text-ink-3">Choose Include or Exclude on a partner to recalculate the plans. This shows what is on record about each business, never whether it is willing.</p>
        <ul className="mt-4 divide-y divide-line border-t border-line">
          {sim.candidates.map((c) => {
            const isInc = includeIds.includes(c.id);
            const isExc = excludeIds.includes(c.id);
            const inPlan = activePlan.members.some((m) => m.sme_id === c.id);
            const choice: Choice = isInc ? "include" : isExc ? "exclude" : "auto";
            return (
              <li key={c.id} className={cn("flex flex-wrap items-center gap-x-6 gap-y-3 px-5 py-3.5", inPlan && "bg-teal-50/50", !c.eligible && "opacity-65")}>
                <div className="min-w-0 flex-1 basis-56">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-sm font-semibold text-ink">{c.name}</span>
                    {inPlan && <Badge tone="teal">In this plan</Badge>}
                  </div>
                  <p className="mt-0.5 text-[13px] text-ink-3">
                    {c.district_name} · {c.sector} · {c.capacity_status === "verified" ? "capacity confirmed by document" : "capacity self-declared"}
                  </p>
                </div>
                <dl className="flex shrink-0 gap-6 text-right">
                  <div>
                    <dt className="text-xs text-ink-3">Capacity</dt>
                    <dd className="tnum font-mono text-sm font-semibold text-ink">
                      {formatNumber(c.capacity)} <span className="font-sans font-normal text-ink-3">{spokenUnit(c.capacity_unit)}</span>
                    </dd>
                  </div>
                  <div>
                    <dt className="text-xs text-ink-3">Unit cost</dt>
                    <dd className="tnum font-mono text-sm text-ink-2">{formatRM(c.unit_cost)}</dd>
                  </div>
                </dl>
                {!c.eligible ? (
                  <p className="w-56 shrink-0 text-[13px] leading-relaxed text-danger sm:w-64">{c.ineligible_reason}</p>
                ) : (
                  <Segmented<Choice>
                    label={`Choice for ${c.name}`}
                    value={choice}
                    onChange={(mode) => setPartner(c.id, mode)}
                    size="sm"
                    options={[
                      { value: "auto", label: "Solver decides" },
                      { value: "include", label: "Include" },
                      { value: "exclude", label: "Exclude" },
                    ]}
                  />
                )}
              </li>
            );
          })}
        </ul>
      </Card>
    </div>
  );
}

/* ------------------------------------------------------------------ who complements you */

function DiscoveryTab({ oppId, onPlanWith }: { oppId: number; onPlanWith: (smeId: number) => void }) {
  const { data: view } = useApi<GraphView>(`/graph/view?opportunity_id=${oppId}`);
  const { data: partners } = useApi<PartnersResponse>(`/graph/partners?opportunity_id=${oppId}&limit=12`);
  const { data: contributors } = useApi<Contributors>(`/graph/opportunities/${oppId}/contributors`);
  const { data: caps } = useApi<SystemCapabilities>("/system/capabilities");

  // Certificate lookup: it starts on the first certificate this tender asks for.
  const [standard, setStandard] = useState("");
  const [requested, setRequested] = useState<string | null>(null);
  const [verifiedOnly, setVerifiedOnly] = useState(true);
  const [autoFilled, setAutoFilled] = useState(false);
  const firstCert = view?.nodes.find((n) => n.type === "certification")?.label ?? null;
  if (!autoFilled && firstCert) {
    setAutoFilled(true);
    setStandard(firstCert);
    setRequested(firstCert);
  }
  const holders = useApi<CertificateHolders>(requested ? `/graph/certifications/${encodeURIComponent(requested)}/holders?verified_only=${verifiedOnly}` : null);

  const all = partners?.partners ?? [];
  const useful = all.filter((p) => p.closes.length > 0 || p.readiness_gaps.length > 0);
  const volumeOnly = all.filter((p) => p.closes.length === 0 && p.readiness_gaps.length === 0);
  const standards = [...new Set([...(view?.nodes.filter((n) => n.type === "certification").map((n) => n.label) ?? []), ...(requested ? [requested] : [])])];
  const reqLink = (reqId: number) => `/opportunities?selected=${oppId}&req=${reqId}`;
  const storageNote = caps?.knowledge_graph.storage_label
    ? `Stored in the ${caps.knowledge_graph.storage_label.toLowerCase()}: the same database as the rest of SEZLink, read as a graph when needed.`
    : undefined;

  return (
    <div className="space-y-8">
      {view ? (
        <RelationshipMap view={view} storageNote={storageNote} />
      ) : (
        <Card className="p-10 text-center">
          <div role="status" aria-label="Drawing the relationships">
            <span className="progress-line mx-auto block w-48" />
            <p className="mt-4 text-sm text-ink-2">Drawing the relationships…</p>
          </div>
        </Card>
      )}

      <div className="grid items-start gap-8 lg:grid-cols-2">
        <section className="min-w-0 space-y-4" aria-label="Businesses that complement yours">
          <SectionHeading title="Businesses that bring what you have not shown yet" description={`${useful.length} on record. Each is followed by the records that make it relevant, so you can check the reason yourself.`} />
          {partners && useful.length === 0 && (
            <Notice tone="info" role="note">No business on record meets a requirement of this tender that your business has not evidenced.</Notice>
          )}
          <ul className="space-y-3">
            {useful.map((p) => (
              <li key={p.sme_id} className="rounded-lg border border-line bg-surface p-4">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-display text-base font-semibold text-ink">{p.label}</span>
                      {p.is_demo && <Badge tone="neutral">Demonstration business</Badge>}
                    </div>
                    <p className="mt-0.5 font-mono text-xs text-ink-3">
                      {p.code} · {p.district_name} ({stops(p.corridor_distance)}) · {p.sector}
                    </p>
                  </div>
                  <dl className="flex shrink-0 gap-5 text-right">
                    <div>
                      <dt className="text-xs text-ink-3">Capacity</dt>
                      <dd className="tnum font-mono text-sm font-semibold text-ink">
                        {formatNumber(p.capacity)} <span className="font-sans font-normal text-ink-3">{p.capacity_unit || "units/month"}</span>
                      </dd>
                    </div>
                    <div>
                      <dt className="text-xs text-ink-3">Unit cost</dt>
                      <dd className="tnum font-mono text-sm text-ink-2">{formatRM(p.unit_cost)}</dd>
                    </div>
                  </dl>
                </div>
                <p className="mt-3 rounded-md border border-teal-200 bg-teal-50 px-3.5 py-2.5 text-sm leading-relaxed text-ink">{p.why}</p>
                {p.closes.length > 0 && (
                  <div className="mt-3">
                    <p className="text-[13px] font-semibold text-ink">What it closes for this tender</p>
                    <ul className="mt-1.5 space-y-1.5">
                      {p.closes.map((c) => (
                        <li key={c.requirement_id} className="text-[13px] leading-relaxed text-ink-2">
                          <span className={cn("mr-1.5 rounded-xs px-1.5 py-px font-mono text-xs tracking-[0.04em] uppercase", c.level === "mandatory" ? "bg-navy-900 text-paper" : "text-ink-3")}>{c.level}</span>
                          {c.requirement}. It {howText(c.how)}.{" "}
                          <Link href={reqLink(c.requirement_id)} className="rounded-sm font-medium whitespace-nowrap text-teal-700 hover:underline">
                            Review the clause
                          </Link>
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
                {p.readiness_gaps.length > 0 && (
                  <p className="mt-2 text-[13px] leading-relaxed text-ink-2">
                    Also covers {p.readiness_gaps.length} readiness {p.readiness_gaps.length === 1 ? "requirement" : "requirements"} you are missing: {p.readiness_gaps.map((g) => `${g.criterion} (it ${howText(g.how)})`).join("; ")}.
                  </p>
                )}
                <Button variant="secondary" size="sm" className="mt-3" onClick={() => onPlanWith(p.sme_id)}>
                  Plan a joint bid with this business <ArrowRight aria-hidden="true" />
                </Button>
              </li>
            ))}
          </ul>
          {volumeOnly.length > 0 && (
            <details className="group rounded-lg border border-line bg-surface">
              <summary className="flex cursor-pointer list-none items-center gap-2 rounded-lg px-4 py-3 text-sm font-medium text-ink-2 transition-colors duration-150 hover:text-teal-700 [&::-webkit-details-marker]:hidden">
                <ChevronDown className="size-4 shrink-0 text-ink-3 transition-transform duration-200 group-open:rotate-180" aria-hidden="true" />
                {volumeOnly.length} other {volumeOnly.length === 1 ? "business adds" : "businesses add"} volume only
              </summary>
              <ul className="space-y-1.5 border-t border-line px-4 py-3 text-[13px] text-ink-2">
                {volumeOnly.map((p) => (
                  <li key={p.sme_id}>
                    {p.label} · {p.district_name} · {formatNumber(p.capacity)} {p.capacity_unit || "units/month"}
                  </li>
                ))}
              </ul>
            </details>
          )}
        </section>

        <div className="min-w-0 space-y-8">
          <section className="space-y-4" aria-label="What you have not evidenced for this tender">
            <SectionHeading title="What you have not evidenced yet" description={`${partners?.gaps.length ?? 0} requirements of this tender open on your side.`} />
            {partners && partners.gaps.length === 0 && <Notice tone="success" role="note">Nothing is open for this tender on your side.</Notice>}
            <Card className="divide-y divide-line overflow-hidden">
              {(partners?.gaps ?? []).map((g) => (
                <div key={g.requirement_id} className="space-y-1.5 px-4 py-3">
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <span className="text-sm font-semibold text-ink">{g.name}</span>
                    <span className={cn("rounded-xs px-1.5 py-px font-mono text-xs tracking-[0.04em] uppercase", g.level === "mandatory" ? "bg-navy-900 text-paper" : "text-ink-3")}>{g.level}</span>
                  </div>
                  <p className="text-[13px] leading-relaxed text-ink-2">
                    {g.closers > 0 ? `${g.closers} ${g.closers === 1 ? "business" : "businesses"} on record ${g.closers === 1 ? "meets" : "meet"} this with evidence.` : "No business on record meets this with evidence."}
                  </p>
                  {!g.has_rule && (
                    <Link href={reqLink(g.requirement_id)} className="inline-flex items-center gap-1 rounded-sm text-[13px] font-medium text-teal-700 hover:underline">
                      A person has to decide this one: review the clause <ArrowRight className="size-3.5" aria-hidden="true" />
                    </Link>
                  )}
                </div>
              ))}
            </Card>
          </section>

          <section className="space-y-4" aria-label="Which businesses hold a certificate">
            <SectionHeading title="Which businesses hold a certificate" description="Counts certificates recorded as verified and in date, unless you ask for the others as well." />
            <Card>
              <CardBody className="space-y-3">
                <form
                  className="flex gap-2"
                  onSubmit={(e) => {
                    e.preventDefault();
                    setRequested(standard.trim());
                  }}
                >
                  <input
                    list="certificate-standards"
                    value={standard}
                    onChange={(e) => setStandard(e.target.value)}
                    placeholder="e.g. ISO 9001"
                    aria-label="Certificate standard"
                    className="input min-w-0 flex-1"
                  />
                  <datalist id="certificate-standards">
                    {standards.map((s) => (
                      <option key={s} value={s} />
                    ))}
                  </datalist>
                  <Button type="submit" disabled={!standard.trim()} className="h-[2.75rem]">
                    <Search className="size-4" aria-hidden="true" /> Find
                  </Button>
                </form>
                {holders.error && <Notice tone="warning" role="alert">{holders.error.message}</Notice>}
                {holders.data && holders.data.standard && (
                  <div className="overflow-hidden rounded-md border border-line">
                    <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line bg-surface-2 px-4 py-2.5">
                      <span className="text-sm font-semibold text-ink">{holders.data.standard}</span>
                      <label className="flex items-center gap-2 text-[13px] text-ink-2">
                        <input type="checkbox" checked={!verifiedOnly} onChange={(e) => setVerifiedOnly(!e.target.checked)} className="size-4 accent-teal-600" />
                        Include records that are not current
                      </label>
                    </div>
                    {holders.data.holders.length === 0 ? (
                      <p className="px-4 py-4 text-sm text-ink-2">{verifiedOnly ? "No business on record holds this certificate as verified and in date." : "No business on record holds this certificate."}</p>
                    ) : (
                      <ul className="divide-y divide-line">
                        {holders.data.holders.map((h) => (
                          <li key={h.sme_id} className="flex flex-wrap items-center justify-between gap-2 px-4 py-2.5">
                            <div>
                              <div className="text-sm font-semibold text-ink">{h.label}</div>
                              <div className="text-xs text-ink-3">
                                {h.district_name} · {h.sector}
                              </div>
                            </div>
                            <div className="text-right font-mono text-xs">
                              <div className={h.status === "verified" && !h.expired ? "text-success" : "text-warning"}>
                                {h.expired ? "Expired" : h.status === "verified" ? "Verified" : "Self-declared"}
                                {h.expiry_date ? ` · to ${h.expiry_date}` : ""}
                              </div>
                              {h.document && <div className="text-ink-3">{h.document}</div>}
                            </div>
                          </li>
                        ))}
                      </ul>
                    )}
                    {(holders.data.not_current.declared > 0 || holders.data.not_current.expired > 0) && (
                      <p className="border-t border-line px-4 py-2 text-xs text-ink-3">
                        Also recorded, but not current: {holders.data.not_current.declared} self-declared, {holders.data.not_current.expired} expired.
                      </p>
                    )}
                    {holders.data.required_by.length > 0 && (
                      <p className="border-t border-line px-4 py-2 text-xs text-ink-3">Required by: {holders.data.required_by.map((r) => `${r.opportunity_code} (${r.level})`).join(", ")}.</p>
                    )}
                  </div>
                )}
              </CardBody>
            </Card>
          </section>
        </div>
      </div>

      {contributors && (
        <section className="space-y-4" aria-label="Who could contribute to this opportunity">
          <SectionHeading
            title={`Who could contribute to ${contributors.opportunity.code}`}
            description={
              <>
                For each requirement, the businesses on record that meet it with evidence and the record that shows it.
                {contributors.opportunity.required_capacity != null && ` The tender asks for ${formatNumber(contributors.opportunity.required_capacity)} ${spokenUnit(contributors.opportunity.capacity_unit)}.`}
              </>
            }
          />
          <Card className="scroll-thin overflow-x-auto">
            <table className="w-full border-collapse text-left text-[13px]">
              <thead>
                <tr className="border-b border-line bg-surface-2 font-mono text-xs text-ink-3">
                  <th scope="col" className="py-2.5 pr-3 pl-5 font-medium">Requirement</th>
                  <th scope="col" className="py-2.5 pr-5 pl-3 font-medium">Businesses that meet it with evidence</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {contributors.requirements.map((r) => (
                  <tr key={r.requirement_id}>
                    <td className="py-3 pr-3 pl-5 align-top">
                      <div className="font-semibold text-ink">{r.requirement}</div>
                      <div className="mt-0.5 font-mono text-xs text-ink-3">
                        {r.level} · {r.category.replace(/_/g, " ")}
                        {!r.has_rule && " · a person decides"}
                      </div>
                    </td>
                    <td className="py-3 pr-5 pl-3 align-top text-ink-2">
                      {r.met_by.length === 0 ? (
                        <span className="text-ink-3">No business on record meets this with evidence.</span>
                      ) : (
                        <ul className="space-y-1">
                          {r.met_by.map((m) => (
                            <li key={m.sme_id}>
                              <span className="font-semibold text-ink">{m.label}</span> ({m.district_name}) {howText(m.how)}
                            </li>
                          ))}
                        </ul>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Card>
          {contributors.requirements_no_business_meets.length > 0 && (
            <Notice tone="warning" role="note">
              {contributors.requirements_no_business_meets.length} {contributors.requirements_no_business_meets.length === 1 ? "requirement is" : "requirements are"} met by no business on record:{" "}
              {contributors.requirements_no_business_meets.map((r) => r.requirement).join("; ")}.
            </Notice>
          )}
        </section>
      )}
    </div>
  );
}

/* ------------------------------------------------------------------ page */

type Tab = "discover" | "plan";

function ConsortiumInner() {
  const searchParams = useSearchParams();
  const { canEdit } = useSession();
  const { data: opps } = useApi<OppListResponse>("/opportunities");
  const { data: caps } = useApi<SystemCapabilities>("/system/capabilities");
  const [tab, setTab] = useState<Tab>(searchParams.get("plan") === "1" ? "plan" : "discover");
  const [oppChoice, setOppChoice] = useState<number | null>(searchParams.get("opp") ? Number(searchParams.get("opp")) : null);
  // A partner chosen on the discovery tab is carried into the planner.
  const [planWith, setPlanWith] = useState<number[]>([]);
  // Until one is chosen, the demonstration opportunity the workspace opens on is the one shown.
  const fallback = opps?.items.find((o) => o.code === "OPP-0042") ?? opps?.items[0];
  const oppId = oppChoice ?? fallback?.id ?? null;
  const maxMembers = caps?.limits?.max_members_per_consortium ?? 4;

  return (
    <div className="space-y-6">
      <PageHeader
        title="Partners & consortium"
        description="Find businesses that hold what a tender asks for and you have not shown, then have the solver check which partner plans reach the volume and satisfy every rule."
        actions={
          <>
            <select
              aria-label="Target opportunity"
              value={oppId ?? ""}
              onChange={(e) => {
                setOppChoice(Number(e.target.value));
                setPlanWith([]);
              }}
              className="input max-w-full sm:max-w-[360px]"
            >
              {(opps?.items || []).map((o) => (
                <option key={o.id} value={o.id}>
                  {o.code} · {o.title}
                  {o.required_capacity ? ` (${formatNumber(o.required_capacity)} ${o.capacity_unit || "units/month"})` : ""}
                </option>
              ))}
            </select>
            <Segmented<Tab>
              label="Partner workspace"
              value={tab}
              onChange={setTab}
              panelId="partner-workspace"
              className="h-[2.75rem]"
              options={[
                { value: "discover", label: "Who complements you" },
                { value: "plan", label: "Plan a joint bid" },
              ]}
            />
          </>
        }
      />

      <div key={tab} id="partner-workspace" role="tabpanel" className="tab-panel">
        {oppId &&
          (tab === "discover" ? (
            <DiscoveryTab key={`discover-${oppId}`} oppId={oppId} onPlanWith={(smeId) => { setPlanWith([smeId]); setTab("plan"); }} />
          ) : (
            <PlannerTab key={`plan-${oppId}-${planWith.join(",")}`} oppId={oppId} canEdit={canEdit} maxMembers={maxMembers} initialInclude={planWith} />
          ))}
      </div>
    </div>
  );
}

export default function ConsortiumPage() {
  return (
    <Suspense fallback={<PageSkeleton figures={4} />}>
      <ConsortiumInner />
    </Suspense>
  );
}
