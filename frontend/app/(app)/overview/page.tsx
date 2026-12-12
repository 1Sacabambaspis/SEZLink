"use client";

import Link from "next/link";
import { ArrowRight, FileDown, Lightbulb, Upload } from "lucide-react";
import { useApi } from "@/lib/api";
import type { OpportunitySummary, ReadinessFinding, ReadinessPayload, SMESummary } from "@/lib/types";
import { ActivityList, isSessionEvent, type ActivityResponse } from "@/components/atlas/ActivityList";
import { Badge } from "@/components/signal/Badge";
import { Card, CardBody, CardHeader, CardTitle } from "@/components/signal/Card";
import { BarLegend, EvidenceBar, Meter } from "@/components/signal/EvidenceBar";
import { StatusMark } from "@/components/signal/StatusMark";
import { ErrorState, Kpi, PageHeader, PageSkeleton, SectionHeading } from "@/components/signal/Layout";
import { Button } from "@/components/ui/button";
import { countsShort, countsText, dimensionStatus, opportunityPathway, plural, type Pathway } from "@/lib/readiness";

interface DocListResponse {
  items: Array<{ id: number; processing_status: string; is_demo: boolean }>;
}

interface OverviewResponse {
  sme: SMESummary;
  position_statement: string;
  readiness: ReadinessPayload;
  needs_attention: ReadinessFinding[];
  opportunities: OpportunitySummary[];
  nearest_opportunity: OpportunitySummary | null;
  recent_activity: unknown[];
  demo_mode: boolean;
}

const STATUS_TONE = { success: "text-success", neutral: "text-ink-2", muted: "text-ink-3", danger: "text-danger" } as const;

/** A tender as one line of the pipeline: how well it matches, and what stands between the business and it. */
function OpportunityLine({ opp, pathway, capacityUnit }: { opp: OpportunitySummary; pathway: Pathway; capacityUnit?: string | null }) {
  const fit = opp.match?.fit ?? 0;
  const unit = (opp.capacity_unit || capacityUnit || "units/month").replace("/", " per ");
  return (
    <li className="py-3 first:pt-0 last:pb-0">
      <div className="flex items-baseline justify-between gap-3">
        <Link href={`/opportunities?selected=${opp.id}`} className="min-w-0 truncate text-sm font-medium text-ink transition-colors hover:text-teal-700">
          {opp.title}
        </Link>
        <span className="tnum shrink-0 font-display text-base font-semibold text-ink">{Math.round(fit)}%</span>
      </div>
      <Meter value={fit} label={`Match for ${opp.title}`} size="xs" className="mt-1.5" />
      <p className="mt-1.5 truncate text-xs text-ink-3">
        <span className="font-mono">{opp.code}</span> · {opp.district_name}
        {opp.required_capacity != null && ` · ${opp.required_capacity.toLocaleString("en-MY")} ${unit}`}
      </p>
      <p className="mt-0.5 text-xs text-ink-2">{pathway.label}</p>
    </li>
  );
}

export default function OverviewPage() {
  const { data, loading, error, reload } = useApi<OverviewResponse>("/dashboard/overview");
  const { data: audit } = useApi<ActivityResponse>("/audit?limit=10");
  const { data: documents } = useApi<DocListResponse>("/documents?document_type=evidence");

  if (loading || !data) {
    return error ? (
      <ErrorState title="The overview could not be loaded" message={error?.message ?? "Its figures did not arrive. Try again."} onRetry={() => void reload()} />
    ) : (
      <PageSkeleton figures={4} />
    );
  }

  const sc = data.readiness.scores;
  const c = sc.counts;
  const open = Math.max(0, sc.applicable_criteria - c.verified);
  const nextBand = data.readiness.next_band;
  const top = data.needs_attention[0];
  const opportunities = [...data.opportunities].sort((a, b) => (b.match?.fit ?? 0) - (a.match?.fit ?? 0));
  const best = opportunities[0];
  const capacity = data.sme.capacity_value;
  const pathways = opportunities.map((opp) => opportunityPathway(opp, capacity, data.sme.capacity_unit));
  const tally = { alone: 0, partners: 0, gaps: 0 };
  for (const pathway of pathways) tally[pathway.kind] += 1;
  const activity = (audit?.items ?? []).filter((item) => !isSessionEvent(item)).slice(0, 5);
  // The findings after the first one, largest gain first: the first is already the step to start with.
  const findings = data.needs_attention.slice(1, 6);
  const files = documents?.items ?? [];
  const unreadable = files.filter((d) => d.processing_status === "failed").length;
  const pending = files.filter((d) => d.processing_status !== "failed" && d.processing_status !== "completed").length;
  const read = files.length - unreadable - pending;
  const openBreakdown = countsShort({ declared: c.declared, needs_verification: c.needs_verification, missing: c.missing, absent: c.absent });

  return (
    <div className="space-y-8">
      <PageHeader
        title="Welcome back"
        description={
          <>
            <span className="font-semibold text-ink-2">{data.sme.company_name}</span> stands at{" "}
            <span className="tnum font-semibold text-ink">{sc.reported.toFixed(1)} of 100</span> ({data.readiness.band.name}). {c.verified} of{" "}
            {sc.applicable_criteria} requirements are verified with documents; {open} {plural(open, "is", "are")} still open.
          </>
        }
        actions={
          <>
            <Button variant="secondary" asChild>
              <Link href="/reports">
                <FileDown aria-hidden="true" />
                Export report
              </Link>
            </Button>
            <Button asChild>
              <Link href="/analysis">
                <Upload aria-hidden="true" />
                Upload a document
              </Link>
            </Button>
          </>
        }
      />

      {/* Four compact indicators: one row, each with the one figure that matters and what it rests on */}
      <div className="grid grid-cols-2 gap-4 xl:grid-cols-4">
        <Kpi
          label="Readiness score"
          value={sc.reported.toFixed(1)}
          unit="of 100"
          bar={<Meter value={sc.reported} label="Readiness score out of 100" size="xs" />}
          hint={nextBand ? `${nextBand.points_to.toFixed(1)} points to ${nextBand.name}` : "In the top band"}
        />
        <Kpi
          label="Verified requirements"
          value={c.verified}
          unit={`of ${sc.applicable_criteria}`}
          tone="success"
          bar={
            <EvidenceBar
              size="xs"
              total={sc.applicable_criteria}
              segments={[
                { value: c.verified, tone: "success", label: "verified" },
                { value: c.declared, tone: "declared", label: "self-declared" },
              ]}
            />
          }
          hint={openBreakdown || "Every requirement is verified"}
        />
        <Kpi
          label="Best opportunity match"
          value={best ? `${Math.round(best.match?.fit ?? 0)}%` : "—"}
          bar={best ? <Meter value={best.match?.fit ?? 0} label={`Match for ${best.title}`} size="xs" /> : undefined}
          hint={best ? `${best.code} · ${best.title}` : "No opportunity on record"}
        />
        <Kpi
          label="Evidence still needed"
          value={open}
          unit={`of ${sc.applicable_criteria}`}
          bar={
            <EvidenceBar
              size="xs"
              total={sc.applicable_criteria}
              segments={[
                { value: c.missing, tone: "na", label: "no evidence yet" },
                { value: c.absent, tone: "danger", label: "not in place" },
                { value: c.declared, tone: "declared", label: "self-declared" },
              ]}
            />
          }
          hint={countsShort({ missing: c.missing, absent: c.absent, declared: c.declared }) || "Every requirement is verified"}
        />
      </div>

      <div className="grid items-start gap-6 xl:grid-cols-12">
        <div className="space-y-6 xl:col-span-7">
          {/* The one thing to do next, chosen by the largest gain it gives */}
          {top && (
            <Card className="border-teal-200 bg-teal-50">
              <div className="flex gap-4 p-5">
                <span className="flex size-10 shrink-0 items-center justify-center rounded-full bg-teal-600 text-white">
                  <Lightbulb className="size-5" aria-hidden="true" />
                </span>
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <h2 className="font-display text-lg font-semibold leading-6 text-ink">Add evidence for {top.criterion_name.toLowerCase()}</h2>
                    <Badge tone="teal" className="tnum font-mono">
                      +{top.points.toFixed(1)} points
                    </Badge>
                  </div>
                  <p className="mt-1 text-sm leading-relaxed text-ink-2">{top.recommendation}</p>
                  <Button size="sm" className="mt-3" asChild>
                    <Link href={`/readiness#${top.criterion_code}`}>
                      Start this step
                      <ArrowRight aria-hidden="true" />
                    </Link>
                  </Button>
                </div>
              </div>
            </Card>
          )}

          <Card>
            <CardHeader>
              <CardTitle as="h2">Readiness by business dimension</CardTitle>
              <Button variant="tertiary" size="sm" asChild>
                <Link href="/readiness">
                  Full report <ArrowRight aria-hidden="true" />
                </Link>
              </Button>
            </CardHeader>
            <CardBody className="pt-4">
              <ul className="divide-y divide-line">
                {data.readiness.dimensions.map((dim) => {
                  const status = dimensionStatus(dim);
                  return (
                    <li key={dim.key}>
                      <Link href="/readiness" className="group block py-3 outline-none first:pt-0 last:pb-0 focus-visible:rounded-sm">
                        <div className="flex items-baseline justify-between gap-4">
                          <span className="truncate text-sm font-medium text-ink transition-colors group-hover:text-teal-700">{dim.name}</span>
                          <span className="tnum shrink-0 text-sm text-ink">
                            <span className="font-semibold">{dim.reported.toFixed(1)}</span>
                            <span className="text-ink-3"> / {dim.weight}</span>
                          </span>
                        </div>
                        <EvidenceBar
                          size="xs"
                          total={dim.applicable}
                          animate={false}
                          className="mt-2.5"
                          segments={[
                            { value: dim.counts.verified, tone: "success", label: "verified" },
                            { value: dim.counts.declared, tone: "declared", label: "self-declared" },
                            { value: dim.counts.absent, tone: "danger", label: "not in place" },
                          ]}
                        />
                        <div className="mt-1.5 flex flex-wrap items-baseline justify-between gap-x-4 gap-y-0.5">
                          <span className="text-xs text-ink-3">{countsText(dim.counts)}</span>
                          <span className={`text-[13px] font-medium ${STATUS_TONE[status.tone]}`}>{status.label}</span>
                        </div>
                      </Link>
                    </li>
                  );
                })}
              </ul>
              <p className="mt-4 text-xs leading-relaxed text-ink-3">
                A bar shows the requirements of each dimension: verified with documents, self-declared, and the rest with nothing on file yet. Missing evidence is not a missing
                capability.
              </p>
            </CardBody>
          </Card>
        </div>

        <Card className="xl:col-span-5">
          <CardHeader>
            <CardTitle as="h2">Opportunity pipeline</CardTitle>
            <Badge tone="neutral" className="tnum">
              {opportunities.length} {plural(opportunities.length, "tender")}
            </Badge>
          </CardHeader>
          <CardBody className="pt-4">
            <p className="text-sm leading-relaxed text-ink-3">
              Grouped by what stands between your business and each tender: the monthly volume against the capacity on file, and the mandatory requirements still open.
            </p>
            <div className="mt-4">
              <EvidenceBar
                segments={[
                  { value: tally.alone, tone: "teal", label: "on your own" },
                  { value: tally.partners, tone: "navy", label: "with partners" },
                  { value: tally.gaps, tone: "na", label: "gaps to close" },
                ]}
              />
              <BarLegend
                className="mt-2.5"
                items={[
                  { tone: "teal", label: <><span className="tnum font-semibold text-ink">{tally.alone}</span> on your own</> },
                  {
                    tone: "navy",
                    label: (
                      <>
                        <span className="tnum font-semibold text-ink">{tally.partners}</span> {tally.partners === 1 ? "needs" : "need"} partner volume
                      </>
                    ),
                  },
                  { tone: "na", label: <><span className="tnum font-semibold text-ink">{tally.gaps}</span> with gaps to close</> },
                ]}
              />
            </div>
            {opportunities.length ? (
              <ul className="mt-4 divide-y divide-line">
                {opportunities.slice(0, 4).map((opp, i) => (
                  <OpportunityLine key={opp.id} opp={opp} pathway={pathways[i]} capacityUnit={data.sme.capacity_unit} />
                ))}
              </ul>
            ) : (
              <p className="mt-4 rounded-md bg-surface-2 px-4 py-6 text-center text-sm text-ink-3">No opportunity is on record yet.</p>
            )}
            <Button variant="tertiary" size="sm" className="mt-4" asChild>
              <Link href="/opportunities">
                See all opportunities <ArrowRight aria-hidden="true" />
              </Link>
            </Button>
          </CardBody>
        </Card>
      </div>


      <section aria-labelledby="recommended-heading" className="space-y-3">
        <SectionHeading
          id="recommended-heading"
          title="Opportunities matched to your business"
          description="Sorted by match. Match is capped by the mandatory requirements: a tender scores no higher than its open mandatory requirements allow."
          action={
            <Button variant="secondary" size="sm" asChild>
              <Link href="/opportunities">Browse opportunities</Link>
            </Button>
          }
        />
        <Card>
          {/* A table where it fits; one card per tender on a phone, where columns would be cut off */}
          <div className="scroll-thin hidden overflow-x-auto md:block">
            <table className="w-full border-collapse text-left text-sm">
              <caption className="sr-only">Opportunities sorted by match</caption>
              <thead>
                <tr className="border-b border-line font-mono text-xs font-medium tracking-[0.04em] text-ink-3 uppercase">
                  <th scope="col" className="py-2.5 pr-3 pl-5 font-medium">Opportunity</th>
                  <th scope="col" className="px-3 py-2.5 font-medium">District</th>
                  <th scope="col" className="px-3 py-2.5 text-right font-medium">Volume needed</th>
                  <th scope="col" className="px-3 py-2.5 font-medium">Mandatory met</th>
                  <th scope="col" className="py-2.5 pr-3 pl-3 font-medium">Match</th>
                  <th scope="col" className="py-2.5 pr-5 pl-3 text-right font-medium">Next step</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {opportunities.map((opp, i) => {
                  const pathway = pathways[i];
                  const fit = opp.match?.fit ?? 0;
                  return (
                    <tr key={opp.id} className="transition-colors hover:bg-teal-50/60">
                      <td className="py-3 pr-3 pl-5">
                        <Link href={`/opportunities?selected=${opp.id}`} className="font-medium text-ink hover:text-teal-700">
                          {opp.title}
                        </Link>
                        <span className="mt-0.5 block font-mono text-xs text-ink-3">{opp.code}</span>
                      </td>
                      <td className="px-3 py-3 whitespace-nowrap text-ink-2">{opp.district_name}</td>
                      <td className="tnum px-3 py-3 text-right whitespace-nowrap text-ink-2">
                        {opp.required_capacity != null ? (
                          <>
                            {opp.required_capacity.toLocaleString("en-MY")} <span className="text-ink-3">{(opp.capacity_unit || "units/month").replace("/", " per ")}</span>
                          </>
                        ) : (
                          "Not stated"
                        )}
                      </td>
                      <td className="px-3 py-3">
                        <div className="flex items-center gap-2.5">
                          <Meter
                            value={opp.match?.mandatory_met ?? 0}
                            max={opp.match?.mandatory_total || 1}
                            size="xs"
                            animate={false}
                            tone={(opp.match?.mandatory_met ?? 0) === (opp.match?.mandatory_total ?? 0) ? "success" : "teal"}
                            label="Mandatory requirements met"
                            className="w-20"
                          />
                          <span className="tnum text-ink">
                            {opp.match?.mandatory_met ?? 0} of {opp.match?.mandatory_total ?? 0}
                          </span>
                        </div>
                      </td>
                      <td className="tnum py-3 pr-3 pl-3 font-display text-base font-semibold text-ink">{Math.round(fit)}%</td>
                      <td className="py-3 pr-5 pl-3 text-right">
                        <Button variant="tertiary" size="sm" asChild>
                          <Link href={pathway.href}>
                            {pathway.action} <ArrowRight aria-hidden="true" />
                          </Link>
                        </Button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          <ul className="divide-y divide-line md:hidden">
            {opportunities.map((opp, i) => {
              const pathway = pathways[i];
              return (
                <li key={opp.id} className="p-4">
                  <div className="flex items-baseline justify-between gap-3">
                    <Link href={`/opportunities?selected=${opp.id}`} className="min-w-0 font-medium text-ink">
                      {opp.title}
                    </Link>
                    <span className="tnum font-display text-base font-semibold text-ink">{Math.round(opp.match?.fit ?? 0)}%</span>
                  </div>
                  <p className="mt-0.5 font-mono text-xs text-ink-3">
                    {opp.code} · {opp.district_name} · {opp.match?.mandatory_met ?? 0} of {opp.match?.mandatory_total ?? 0} mandatory met
                  </p>
                  <div className="mt-3 flex flex-wrap items-center justify-between gap-2">
                    <Badge tone={pathway.tone}>{pathway.label}</Badge>
                    <Button variant="tertiary" size="sm" asChild>
                      <Link href={pathway.href}>
                        {pathway.action} <ArrowRight aria-hidden="true" />
                      </Link>
                    </Button>
                  </div>
                </li>
              );
            })}
          </ul>
        </Card>
      </section>

      <div className="grid items-start gap-6 xl:grid-cols-12">
        <section aria-labelledby="findings-heading" className="min-w-0 space-y-3 xl:col-span-7">
          <SectionHeading
            id="findings-heading"
            title="Findings that need your attention"
            description="The assessment findings with the most points to gain, after the step above. Each opens its requirement."
            action={
              <Button variant="tertiary" size="sm" asChild>
                <Link href="/readiness">
                  All findings <ArrowRight aria-hidden="true" />
                </Link>
              </Button>
            }
          />
          <Card>
            <ul className="divide-y divide-line">
              {findings.length ? (
                findings.map((finding) => (
                  <li key={finding.criterion_code}>
                    <Link href={`/readiness#${finding.criterion_code}`} className="group flex flex-wrap items-center gap-x-4 gap-y-1.5 px-5 py-3 outline-none transition-colors duration-150 hover:bg-teal-50/60 focus-visible:bg-teal-50">
                      <span className="min-w-0 flex-1 basis-48">
                        <span className="block text-sm font-semibold leading-snug text-ink group-hover:text-teal-800">{finding.criterion_name}</span>
                        <span className="mt-0.5 block text-[13px] leading-relaxed text-ink-3">{finding.action}</span>
                      </span>
                      <StatusMark status={finding.status} size="xs" />
                      <span className="tnum shrink-0 font-mono text-xs font-medium text-teal-700">+{finding.points.toFixed(1)} points</span>
                      <ArrowRight className="size-4 shrink-0 text-ink-4 transition-transform duration-150 group-hover:translate-x-0.5 group-hover:text-teal-700" aria-hidden="true" />
                    </Link>
                  </li>
                ))
              ) : (
                <li className="px-5 py-5 text-sm text-ink-3">No other finding is open.</li>
              )}
            </ul>
          </Card>
        </section>

        <Card className="xl:col-span-5">
          <CardHeader>
            <CardTitle as="h2">Documents on file</CardTitle>
            <Badge tone="neutral" className="tnum">
              {files.length} {plural(files.length, "file")}
            </Badge>
          </CardHeader>
          <CardBody className="pt-4">
            {files.length ? (
              <>
                <EvidenceBar
                  size="md"
                  total={files.length}
                  segments={[
                    { value: read, tone: "success", label: "read" },
                    { value: pending, tone: "warning", label: "still being read" },
                    { value: unreadable, tone: "danger", label: "could not be read" },
                  ]}
                />
                <BarLegend
                  className="mt-3"
                  items={[
                    { tone: "success", label: <><span className="tnum font-semibold text-ink">{read}</span> read</> },
                    ...(pending ? [{ tone: "warning" as const, label: <><span className="tnum font-semibold text-ink">{pending}</span> still being read</> }] : []),
                    ...(unreadable ? [{ tone: "danger" as const, label: <><span className="tnum font-semibold text-ink">{unreadable}</span> could not be read</> }] : []),
                  ]}
                />
                <p className="mt-4 text-sm leading-relaxed text-ink-2">
                  {c.needs_verification > 0
                    ? `${c.needs_verification} ${plural(c.needs_verification, "requirement")} ${plural(c.needs_verification, "has", "have")} a document waiting to be checked.`
                    : "No document is waiting to be checked."}{" "}
                  {c.declared > 0 ? `${c.declared} ${plural(c.declared, "requirement")} ${plural(c.declared, "is", "are")} stated by your business without a document yet.` : ""}
                </p>
                <Button variant="secondary" size="sm" className="mt-4" asChild>
                  <Link href="/analysis">
                    Review documents <ArrowRight aria-hidden="true" />
                  </Link>
                </Button>
              </>
            ) : (
              <>
                <p className="text-sm leading-relaxed text-ink-3">No document on file yet. A certificate, equipment list or maintenance schedule is read and shown for you to confirm.</p>
                <Button variant="secondary" size="sm" className="mt-4" asChild>
                  <Link href="/analysis">
                    Upload the first one <ArrowRight aria-hidden="true" />
                  </Link>
                </Button>
              </>
            )}
          </CardBody>
        </Card>
      </div>

      <section aria-labelledby="activity-heading" className="max-w-4xl space-y-3">
          <SectionHeading
            id="activity-heading"
            title="Recent activity"
            description="What was confirmed, uploaded or changed in this workspace. Sign-ins are not listed."
            action={
              <Button variant="tertiary" size="sm" asChild>
                <Link href="/settings#audit">
                  All activity <ArrowRight aria-hidden="true" />
                </Link>
              </Button>
            }
          />
          <Card>
            <CardBody>
              <ActivityList items={activity} empty="Nothing has been confirmed or changed yet. Confirm a document or review a requirement and it appears here." />
            </CardBody>
          </Card>
        </section>
    </div>
  );
}
