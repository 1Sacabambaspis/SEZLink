"use client";

import { Suspense, useMemo, useState } from "react";
import { useSearchParams } from "next/navigation";
import Link from "next/link";
import { ArrowRight, FileSearch, Handshake, Upload } from "lucide-react";
import { cn } from "@/lib/utils";
import { describeSource, formatNumber, toSourceRef, useApi } from "@/lib/api";
import { useSession } from "@/lib/session";
import type { EvidenceRef, MatchDetail, MatchedRequirement, OpportunitySummary, RequirementRow, SourceRef } from "@/lib/types";
import { CorridorAtlasMap, districtFilters } from "@/components/atlas/CorridorAtlasMap";
import { EvidenceSearchPanel } from "@/components/atlas/EvidenceSearchPanel";
import { FactList, Methodology } from "@/components/atlas/Methodology";
import { SpanLegend, SpanRow } from "@/components/atlas/RequirementSpan";
import { SourceReference } from "@/components/atlas/SourceReference";
import { Badge, type BadgeTone } from "@/components/signal/Badge";
import { Card, CardBody, CardHeader, CardTitle } from "@/components/signal/Card";
import { EvidenceBar, Meter } from "@/components/signal/EvidenceBar";
import { LoadError, Notice, PageHeader, PageSkeleton, SectionHeading } from "@/components/signal/Layout";
import { StatusMark } from "@/components/signal/StatusMark";
import { Button } from "@/components/ui/button";

interface OppListResponse {
  items: OpportunitySummary[];
  total: number;
  districts: Array<{ key: string; name: string; corridor: number | null }>;
  industries: string[];
}

interface OppDetailResponse {
  opportunity: OpportunitySummary;
  requirements: RequirementRow[];
  match: MatchDetail | null;
  source_document: { id: number; document_name: string; page_count: number | null; extraction_method: string | null } | null;
}

function evidenceList(value: MatchedRequirement["evidence"]): Array<EvidenceRef & { document_id: number }> {
  return Array.isArray(value) ? value.filter((e): e is EvidenceRef & { document_id: number } => Boolean(e?.document_id)) : [];
}

/** What stands between the business and this tender, in one badge. Red only where a requirement is not met. */
function headline(match: MatchDetail | null, fallback: string): { label: string; tone: BadgeTone } {
  if (!match) return { label: fallback, tone: "neutral" };
  if (match.can_fulfil_independently) return { label: "Every mandatory requirement met with evidence", tone: "success" };
  if (match.needs_partner_for_capacity) return { label: "Short of the volume required", tone: "warning" };
  if (match.status === "review_required") return { label: match.status_label || "Needs a person's review", tone: "warning" };
  return { label: match.status_label || "Mandatory requirements not met", tone: "danger" };
}

/**
 * One buyer requirement beside what the business has shown for it, with the way to change the result: confirm a
 * passage where a person has to decide, or correct the record where the engine checks one.
 */
function RequirementDetail({
  matched,
  row,
  source,
  canEdit,
  onReviewed,
}: {
  matched: MatchedRequirement;
  row: RequirementRow | null;
  source: OppDetailResponse["source_document"];
  canEdit: boolean;
  onReviewed: () => Promise<void> | void;
}) {
  const check = row?.check ?? null;
  const needsPerson = Boolean(row && !check);
  const records = evidenceList(matched.evidence);
  const refs = records.map(toSourceRef);
  const tenderRef: SourceRef | null = source
    ? { document_id: source.id, document_name: source.document_name, page: matched.source_page ?? null, locator: matched.source_locator ?? null, document_type: "procurement" }
    : null;
  const indicatorCode = check?.type === "indicator" && typeof check.code === "string" ? check.code : null;
  const recordKind =
    check?.type === "certification" ? "the certificates recorded for your business" : check?.type === "capability" ? "the capabilities recorded for your business" : check?.type === "capacity_min" ? "your monthly capacity" : "your readiness report";
  const LEVEL: BadgeTone = matched.level === "mandatory" ? "dark" : "outline";

  return (
    <Card className="overflow-hidden" aria-label="Selected requirement" data-testid="requirement-detail">
      <div className="space-y-2 border-b border-line px-4 py-4">
        <div className="flex flex-wrap items-center gap-2">
          <Badge mono tone={LEVEL}>
            {matched.level}
          </Badge>
          <StatusMark status={matched.outcome} label={matched.outcome_label} size="xs" />
          {row && <Badge tone="neutral">{needsPerson ? "Decided by a person" : "Checked on your records"}</Badge>}
        </div>
        <h3 className="font-display text-lg font-semibold leading-6 text-ink">{matched.name}</h3>
        {matched.description && matched.description !== matched.name && <p className="text-sm leading-relaxed text-ink-2">{matched.description}</p>}
      </div>

      <div className="space-y-5 p-4">
        <div className="space-y-2">
          <p className="text-[13px] font-semibold text-ink">Where it is written</p>
          {tenderRef ? <SourceReference source={tenderRef} showDocument /> : <p className="text-sm text-ink-3">No source page is recorded for this requirement.</p>}
          {matched.supporting_text && (
            <blockquote className="rounded-md border border-teal-200 bg-teal-50 px-3.5 py-3 text-sm leading-relaxed text-ink italic">“{matched.supporting_text}”</blockquote>
          )}
          {row && (
            <Methodology title="How this requirement was found" summary={row.extraction_method === "llm" ? "Read by a language model from the tender's text, and not verified until a person checks it against the page." : "Found by a wording rule in the tender's text. A rule match has no confidence number."}>
              <FactList
                facts={[
                  ["Found by", row.extraction_method === "llm" ? "A language model" : "A wording rule"],
                  ["Confidence", typeof row.confidence === "number" && row.confidence_source ? `${row.confidence.toFixed(2)} — ${row.confidence_label}` : row.confidence_label || "No confidence number"],
                  [
                    "Quoted wording",
                    row.quote_verified ? "The quoted sentence was found again in the document's own text." : "The quoted sentence could not be found again in the document's own text. Check it against the page.",
                  ],
                ]}
              />
            </Methodology>
          )}
        </div>

        <div className="space-y-2.5 border-t border-line pt-4">
          <p className="text-[13px] font-semibold text-ink">How your business compares</p>
          <p className="text-sm leading-relaxed text-ink-2">{matched.reason}</p>
          {typeof matched.evidence === "string" && matched.evidence && <p className="font-mono text-xs font-medium text-success">{matched.evidence}</p>}
          {records.length > 0 && (
            <ul className="space-y-1.5">
              {records.map((e, i) => (
                <li key={e.id ?? i} className="flex flex-wrap items-center gap-2 rounded-md border border-line bg-canvas px-3 py-2">
                  <SourceReference source={refs[i]} showDocument />
                  {e.origin_label && <Badge tone={matched.outcome === "met" ? "success" : "neutral"}>{e.origin_label}</Badge>}
                </li>
              ))}
            </ul>
          )}
          {matched.shortfall && typeof matched.shortfall === "object" && typeof matched.shortfall.short_by === "number" && (
            <Notice tone="danger" role="note">
              Short by {formatNumber(matched.shortfall.short_by)} {matched.shortfall.unit ? matched.shortfall.unit.replace("/", " per ") : "units per month"}: you have {formatNumber(matched.shortfall.have)} and the buyer needs{" "}
              {formatNumber(matched.shortfall.required)}.
            </Notice>
          )}
        </div>

        {needsPerson && row ? (
          <div className="border-t border-line pt-4">
            <EvidenceSearchPanel target={{ kind: "requirement", id: row.id, name: row.name, description: row.description, hasRule: false }} initialQuery={row.name} readOnly={!canEdit} onDecision={onReviewed} />
          </div>
        ) : (
          <div className="space-y-3 border-t border-line pt-4">
            <Notice tone="info" role="note">
              This requirement is checked against your business records automatically, so it cannot be confirmed from a passage here. To change the result, correct the record it is checked against: {recordKind}.
            </Notice>
            <div className="flex flex-col gap-2">
              {indicatorCode ? (
                <Button variant="tertiary" size="sm" asChild>
                  <Link href={`/readiness#${indicatorCode}`}>
                    Open this requirement in your readiness report <ArrowRight aria-hidden="true" />
                  </Link>
                </Button>
              ) : (
                <Button variant="tertiary" size="sm" asChild>
                  <Link href="/business">
                    Open your business profile <ArrowRight aria-hidden="true" />
                  </Link>
                </Button>
              )}
              {check?.type === "capacity_min" && (
                <Button variant="tertiary" size="sm" asChild>
                  <Link href="/consortium">
                    See whether partners could add the missing volume <ArrowRight aria-hidden="true" />
                  </Link>
                </Button>
              )}
            </div>
          </div>
        )}
      </div>
    </Card>
  );
}

function OpportunitiesInner() {
  const searchParams = useSearchParams();
  const { canEdit } = useSession();
  const initialSelected = searchParams.get("selected");
  const initialReq = searchParams.get("req");
  const [district, setDistrict] = useState("all");
  const [industry, setIndustry] = useState("all");
  const [q, setQ] = useState("");
  const [selectedId, setSelectedId] = useState<number | null>(initialSelected ? Number(initialSelected) : null);
  // A link can name one requirement to open (from the partner workspace, for example).
  const [selectedReqId, setSelectedReqId] = useState<number | null>(initialReq ? Number(initialReq) : null);

  // Full list for map counts across all districts
  const { data: allData } = useApi<OppListResponse>("/opportunities");

  const queryStr = useMemo(() => {
    const p = new URLSearchParams();
    if (district !== "all") p.set("district", district);
    if (industry !== "all") p.set("industry", industry);
    if (q.trim()) p.set("q", q.trim());
    return `/opportunities?${p.toString()}`;
  }, [district, industry, q]);

  const { data: listData, loading: listLoading, error: listError, reload: reloadList } = useApi<OppListResponse>(queryStr);
  // Until one is chosen, the demonstration opportunity the workspace opens on is the one shown.
  const fallback = listData?.items.find((i) => i.code === "OPP-0042") ?? listData?.items[0];
  const activeId = selectedId && listData?.items.some((i) => i.id === selectedId) ? selectedId : (fallback?.id ?? null);
  const { data: detail, loading: detailLoading, error: detailError, reload } = useApi<OppDetailResponse>(activeId ? `/opportunities/${activeId}` : null);

  const mapOpportunities = allData?.items || listData?.items || [];
  const selectedMatched = selectedReqId && detail?.match ? (detail.match.requirements.find((r) => r.id === selectedReqId) ?? null) : null;
  const selectedRow = selectedReqId && detail ? (detail.requirements.find((r) => r.id === selectedReqId) ?? null) : null;
  const unit = detail?.opportunity.capacity_unit || "units/month";
  const shown = listData?.items.length ?? 0;
  const filters = districtFilters(mapOpportunities, district);
  const industries = allData?.industries || listData?.industries || [];

  return (
    <div className="space-y-7">
      <PageHeader
        title="Opportunities"
        description="Buyer tenders and contracts across the Johor–Singapore corridor, each compared requirement by requirement with what your business has on record."
        actions={
          <Button asChild>
            <Link href="/analysis?tab=tender">
              <Upload aria-hidden="true" />
              Upload a buyer tender
            </Link>
          </Button>
        }
      />

      {/* Discovery: the corridor as the map, with the filters beside it once there is room for both at a readable size */}
      <section className="panel-dark grid gap-6 rounded-xl p-5 sm:p-6 xl:grid-cols-[minmax(0,1fr)_minmax(0,2fr)]" aria-label="Find opportunities">
        <div className="grid min-w-0 gap-5 md:grid-cols-2 xl:grid-cols-1">
          <div>
            <label htmlFor="opportunity-search" className="mb-1.5 block text-[13px] font-medium text-on-dark-2">
              Search
            </label>
            <input id="opportunity-search" type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search by title or code…" className="input input-on-dark" />
          </div>
          <div>
            <label htmlFor="opportunity-industry" className="mb-1.5 block text-[13px] font-medium text-on-dark-2">
              Industry
            </label>
            <select id="opportunity-industry" value={industry} onChange={(e) => setIndustry(e.target.value)} className="input input-on-dark">
              <option value="all">All industries</option>
              {industries.map((ind) => (
                <option key={ind} value={ind}>
                  {ind}
                </option>
              ))}
            </select>
          </div>
          <div>
            <p className="mb-1.5 text-[13px] font-medium text-on-dark-2" id="district-filter-label">
              District
            </p>
            <div role="group" aria-labelledby="district-filter-label" className="flex flex-wrap gap-2">
              {filters.map((d) => {
                const on = district === d.key;
                return (
                  <button
                    key={d.key}
                    type="button"
                    aria-pressed={on}
                    onClick={() => setDistrict(d.key)}
                    className={cn(
                      "inline-flex h-9 items-center gap-1.5 rounded-md border px-3 text-[13px] font-medium whitespace-nowrap transition-colors duration-150 focus-visible:ring-2 focus-visible:ring-teal-300/70",
                      on ? "border-teal-300 bg-teal-500 text-white" : "border-white/15 bg-white/[0.05] text-on-dark-2 hover:border-white/40 hover:text-white",
                    )}
                  >
                    {d.label}
                    <span className={cn("tnum font-mono text-xs", on ? "text-white/85" : "text-on-dark-4")}>{d.count}</span>
                  </button>
                );
              })}
            </div>
          </div>
          <p className="mt-auto text-sm leading-relaxed text-on-dark-2">
            Showing <span className="tnum font-semibold text-white">{shown}</span> {shown === 1 ? "opportunity" : "opportunities"} {district !== "all" ? `in ${filters.find((f) => f.key === district)?.label ?? district.replace(/_/g, " ")}` : "across Johor"}. Select a district on the map
            or above to narrow the list.
          </p>
        </div>
        <CorridorAtlasMap className="border border-white/10 shadow-none" opportunities={mapOpportunities} selectedDistrict={district} onSelectDistrict={setDistrict} filters={false} theme="dark" />
      </section>

      <div className="grid items-start gap-6 lg:grid-cols-[minmax(300px,340px)_minmax(0,1fr)]">
        {/* The results: each tender with its match, the open one marked */}
        <Card className="overflow-hidden lg:sticky lg:top-[calc(var(--topbar-h)+1.25rem)]">
          <div className="border-b border-line px-4 py-3">
            <h2 className="font-display text-base font-semibold text-ink">Results</h2>
            <p className="tnum mt-0.5 text-xs text-ink-3">
              {shown} {shown === 1 ? "opportunity" : "opportunities"}, best match first
            </p>
          </div>
          {listError ? (
            <div className="p-4">
              <LoadError error={listError} title="Opportunities could not be listed" onRetry={() => void reloadList()} />
            </div>
          ) : listLoading ? (
            <div className="space-y-3 p-4" role="status" aria-label="Loading opportunities">
              <span className="sr-only">Loading opportunities…</span>
              {[0, 1, 2].map((i) => (
                <div key={i} className="skeleton h-[104px]" />
              ))}
            </div>
          ) : !shown ? (
            <div className="p-5">
              <p className="text-sm text-ink-3">No opportunities match those filters. Choose “All districts” or clear the search.</p>
              <Button
                variant="tertiary"
                size="sm"
                className="mt-2"
                onClick={() => {
                  setDistrict("all");
                  setIndustry("all");
                  setQ("");
                }}
              >
                Clear filters
              </Button>
            </div>
          ) : (
            <ul className="scroll-thin max-h-[760px] divide-y divide-line overflow-y-auto" aria-label="Opportunities">
              {listData?.items.map((opp) => {
                const active = opp.id === activeId;
                const fit = opp.match?.fit ?? 0;
                return (
                  <li key={opp.id}>
                    <button
                      type="button"
                      onClick={() => {
                        setSelectedId(opp.id);
                        setSelectedReqId(null);
                      }}
                      aria-current={active ? "true" : undefined}
                      className={cn(
                        "block w-full px-4 py-3.5 text-left outline-none transition-colors duration-150 focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-teal-500/50",
                        active ? "bg-teal-50 ring-1 ring-teal-300 ring-inset" : "hover:bg-canvas",
                      )}
                    >
                      <div className="flex items-baseline justify-between gap-3">
                        <span className="truncate font-mono text-xs font-medium text-teal-700">{opp.code}</span>
                        <span className="tnum font-display text-base font-semibold text-ink">{Math.round(fit)}%</span>
                      </div>
                      <p className="mt-1 text-sm leading-snug font-semibold text-ink">{opp.title}</p>
                      <Meter value={fit} size="xs" animate={false} className="mt-2" label={`Match for ${opp.title}`} />
                      <p className="mt-2 text-xs leading-relaxed text-ink-3">
                        {opp.district_name} · {opp.industry}
                        {opp.is_demo ? " · demonstration tender" : ""}
                      </p>
                      <p className="tnum mt-0.5 text-xs text-ink-2">{opp.match ? `${opp.match.mandatory_met} of ${opp.match.mandatory_total} mandatory requirements met` : "Not compared yet"}</p>
                    </button>
                  </li>
                );
              })}
            </ul>
          )}
        </Card>

        <div className="min-w-0 space-y-8">
          {detailError ? (
            <LoadError error={detailError} title="The opportunity could not be loaded" onRetry={() => void reload()} />
          ) : detailLoading || !detail ? (
            <PageSkeleton figures={3} />
          ) : (
            <>
              <Card>
                <CardBody className="space-y-5 p-5 sm:p-6">
                  <div className="flex flex-wrap items-start justify-between gap-x-8 gap-y-4">
                    <div className="min-w-0 flex-1 basis-80">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-mono text-sm font-medium text-teal-700">{detail.opportunity.code}</span>
                        <Badge tone={headline(detail.match, detail.opportunity.status).tone}>{headline(detail.match, detail.opportunity.status).label}</Badge>
                        {detail.opportunity.is_demo && <Badge tone="neutral">Demonstration tender</Badge>}
                      </div>
                      <h2 className="mt-2 font-display text-2xl leading-8 font-semibold tracking-[-0.015em] text-ink">{detail.opportunity.title}</h2>
                      <p className="mt-2 max-w-3xl text-sm leading-relaxed text-ink-2">{detail.opportunity.description}</p>
                    </div>

                    {detail.match && (
                      <div className="shrink-0 rounded-lg bg-canvas px-5 py-4">
                        <p className="text-xs text-ink-3">Match</p>
                        <p className="tnum font-display text-[40px] leading-none font-semibold tracking-[-0.02em] text-ink">{Math.round(detail.match.fit)}%</p>
                        <p className="tnum mt-1.5 font-mono text-xs text-ink-2">
                          {detail.match.mandatory.met} of {detail.match.mandatory.total} mandatory met
                        </p>
                      </div>
                    )}
                  </div>

                  {detail.match && (
                    <Notice tone="info" role="note" title="How your business stands against this tender">
                      {detail.match.why_recommended || detail.match.explanation}
                    </Notice>
                  )}

                  <dl className="grid grid-cols-2 gap-px overflow-hidden rounded-md border border-line bg-line sm:grid-cols-4">
                    {[
                      ["Delivery district", detail.opportunity.district_name],
                      ["Volume needed", detail.opportunity.required_capacity ? `${formatNumber(detail.opportunity.required_capacity)} ${unit.replace("/", " per ")}` : "Not stated"],
                      ["Buyer type", detail.opportunity.buyer_type || "Not stated"],
                      ["Target start", detail.opportunity.required_by || "Open"],
                    ].map(([label, value]) => (
                      <div key={label} className="bg-surface p-3.5">
                        <dt className="text-xs text-ink-3">{label}</dt>
                        <dd className="tnum mt-1 text-sm font-semibold text-ink">{value}</dd>
                      </div>
                    ))}
                  </dl>

                  <div className="flex flex-wrap gap-2.5">
                    <Button size="lg" asChild>
                      <Link href={`/consortium?opp=${detail.opportunity.id}`}>
                        <Handshake className="size-4" aria-hidden="true" />
                        Plan partners &amp; capacity for this bid
                      </Link>
                    </Button>
                    {detail.source_document && (
                      <Button variant="secondary" size="lg" asChild>
                        <Link href={`/analysis?tab=tender&doc=${detail.source_document.id}`}>
                          <FileSearch className="size-4" aria-hidden="true" />
                          Inspect the tender&apos;s clauses
                        </Link>
                      </Button>
                    )}
                  </div>
                </CardBody>
              </Card>

              {detail.match && (
                <section className="space-y-4" aria-labelledby="requirements-heading">
                  <SectionHeading
                    id="requirements-heading"
                    title="Requirement by requirement"
                    description="Each requirement of the tender beside what your business has on record for it. Select one to see where it is written and how to change the result."
                    action={<SpanLegend />}
                  />
                  {/* The selected requirement opens in place, under its own row, so it is never far from what was selected */}
                  <Card className="divide-y divide-line overflow-hidden">
                    {detail.match.requirements.map((req) => {
                      const first = evidenceList(req.evidence)[0];
                      const evText = first
                        ? `${describeSource(first, first.page)} · ${first.document_name}${first.origin_label ? ` (${first.origin_label.toLowerCase()})` : ""}`
                        : typeof req.evidence === "string" && req.evidence
                          ? req.evidence
                          : null;
                      const open = selectedReqId === req.id;
                      const matchedRow = open ? req : null;
                      return (
                        <div key={req.id}>
                          <SpanRow
                            selected={open}
                            onSelect={() => setSelectedReqId(open ? null : req.id)}
                            item={{
                              id: req.id,
                              requirement: req.name,
                              level: req.level,
                              sourcePage: req.source_page,
                              smeEvidence: evText || req.reason || "No document on file",
                              outcome: req.outcome,
                              outcomeLabel: req.outcome_label,
                              shortfall: req.shortfall,
                              reason: req.supporting_text || req.description,
                            }}
                          />
                          {matchedRow && selectedRow && (
                            <div className="tab-panel bg-canvas p-3 sm:p-4">
                              <RequirementDetail matched={matchedRow} row={selectedRow} source={detail.source_document} canEdit={canEdit} onReviewed={reload} />
                            </div>
                          )}
                        </div>
                      );
                    })}
                  </Card>
                  {!selectedMatched && (
                    <p className="text-center text-[13px] text-ink-3">Select a requirement to see its clause, your evidence for it, and what you can do about it.</p>
                  )}
                </section>
              )}

              {detail.match && detail.match.roadmap.length > 0 && (
                <Card>
                  <CardHeader className="pb-0">
                    <CardTitle as="h2">Steps to close the remaining gaps</CardTitle>
                  </CardHeader>
                  <CardBody className="pt-3">
                    <p className="mb-4 text-sm leading-relaxed text-ink-3">Each step shows how the match would move if that one requirement were met with evidence. It is arithmetic on the tender&apos;s own requirements, not a forecast.</p>
                    <ol className="divide-y divide-line">
                      {detail.match.roadmap.slice(0, 6).map((step, idx) => {
                        const gain = Math.max(0, step.fit_after - step.fit_before);
                        return (
                          <li key={idx} className="flex flex-wrap items-center justify-between gap-x-6 gap-y-2 py-3">
                            <div className="min-w-0 flex-1 basis-60">
                              <p className="text-sm font-semibold text-ink">{step.requirement}</p>
                              <p className="mt-0.5 text-[13px] leading-relaxed text-ink-2">{step.action}</p>
                            </div>
                            <div className="flex w-48 shrink-0 items-center gap-3">
                              <EvidenceBar
                                size="xs"
                                animate={false}
                                className="flex-1"
                                label={`Match from ${Math.round(step.fit_before)} to ${Math.round(step.fit_after)} per cent`}
                                segments={[
                                  { value: step.fit_before, tone: "steel", label: "now" },
                                  { value: gain, tone: "teal", label: "gain" },
                                ]}
                              />
                              <span className="tnum shrink-0 font-mono text-xs text-ink">
                                {Math.round(step.fit_before)}
                                <ArrowRight className="mx-0.5 inline size-3 text-ink-4" aria-hidden="true" />
                                <span className="font-semibold text-teal-700">{Math.round(step.fit_after)}%</span>
                              </span>
                            </div>
                          </li>
                        );
                      })}
                    </ol>
                  </CardBody>
                </Card>
              )}
            </>
          )}
        </div>
      </div>
    </div>
  );
}

export default function OpportunitiesPage() {
  return (
    <Suspense fallback={<PageSkeleton figures={4} />}>
      <OpportunitiesInner />
    </Suspense>
  );
}
