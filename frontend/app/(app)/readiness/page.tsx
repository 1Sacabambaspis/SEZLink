"use client";

import Link from "next/link";
import { useState } from "react";
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { ArrowRight, Upload } from "lucide-react";
import { useReducedMotion } from "motion/react";
import { useApi } from "@/lib/api";
import { useSession } from "@/lib/session";
import type { CriterionResult, ReadinessFinding, ReadinessPayload, SMESummary, SystemCapabilities } from "@/lib/types";
import { CriterionDialog } from "@/components/atlas/CriterionDialog";
import { Methodology } from "@/components/atlas/Methodology";
import { ReadinessDimensionTable } from "@/components/atlas/ReadinessDimensionTable";
import { Badge } from "@/components/signal/Badge";
import { Card, CardBody, CardHeader, CardTitle } from "@/components/signal/Card";
import { BarLegend, EvidenceBar, Meter } from "@/components/signal/EvidenceBar";
import { LoadError, PageHeader, PageSkeleton, SectionHeading } from "@/components/signal/Layout";
import { StatusKey, StatusMark } from "@/components/signal/StatusMark";
import { Button } from "@/components/ui/button";

interface ReadinessResponse {
  sme: SMESummary;
  readiness: ReadinessPayload;
  rubric?: { version?: string; note?: string };
  history: Array<{
    date: string;
    reported: number;
    demonstrated: number;
    claimed: number;
    is_synthetic_snapshot: boolean;
    triggered_by: string;
  }>;
}

const OPEN_STATUSES = new Set(["declared", "needs_verification", "missing", "absent"]);
const TOOLTIP_STYLE = { backgroundColor: "#1c2b3a", border: "1px solid rgba(255,255,255,0.16)", borderRadius: 10, fontSize: 12, color: "#f5f6f4", padding: "8px 12px" };
const AXIS_TICK = { fontSize: 12, fill: "#9db0c1" };

function dayLabel(date: string): string {
  // The service writes a full timestamp; the day is its first ten characters.
  const day = date.slice(0, 10);
  const parsed = new Date(`${day}T00:00:00`);
  return Number.isNaN(parsed.getTime()) ? day.slice(5) : new Intl.DateTimeFormat("en-MY", { day: "numeric", month: "short" }).format(parsed);
}

export default function ReadinessPage() {
  const { canEdit } = useSession();
  const { data: me } = useApi<SMESummary>("/smes/me");
  const { data, loading, error, reload } = useApi<ReadinessResponse>(me ? `/smes/${me.id}/readiness` : null);
  const { data: caps } = useApi<SystemCapabilities>("/system/capabilities");
  const [editing, setEditing] = useState<CriterionResult | null>(null);
  const [opened, setOpened] = useState(false);
  const reduced = useReducedMotion();

  // A link such as /readiness#q_calibration opens that requirement and its dimension.
  const hash = typeof window === "undefined" ? "" : window.location.hash.replace("#", "");
  const linked = hash && data ? (data.readiness.criteria.find((c) => c.code === hash) ?? null) : null;
  if (!opened && data) {
    setOpened(true);
    if (linked) setEditing(linked);
  }

  const accepts = caps?.document_intelligence.accepts?.length ? caps.document_intelligence.accepts.join(",") : ".pdf,.docx,.xlsx";
  const sizeLabel = caps?.limits?.max_upload_label;
  const credit = data ? Math.round((data.readiness.rules?.declared_credit ?? 0.5) * 100) : 50;

  if (loading || !data) {
    return error ? (
      <LoadError error={error} title="The readiness report could not be loaded" onRetry={() => void reload()} className="max-w-xl" />
    ) : (
      <div role="status" aria-label="Loading" className="space-y-6">
        <span className="sr-only">Loading your business readiness report…</span>
        <PageSkeleton figures={3} />
      </div>
    );
  }

  const sc = data.readiness.scores;
  const c = sc.counts;
  const band = data.readiness.band;
  const next = data.readiness.next_band;
  const declaredCredit = (sc.declared * credit) / 100;
  const chartData = data.history.slice(-8).map((h) => ({
    label: dayLabel(h.date) + (h.is_synthetic_snapshot ? " (sample)" : ""),
    reported: h.reported,
    demonstrated: h.demonstrated,
  }));
  const firstPoint = chartData[0]?.reported ?? sc.reported;
  const delta = sc.reported - firstPoint;
  const trend =
    data.history.length <= 1
      ? "This is the first recorded snapshot of your score."
      : delta > 0
        ? `Your score has risen by ${delta.toFixed(1)} points since the first recorded snapshot.`
        : delta < 0
          ? `Your score has moved down by ${Math.abs(delta).toFixed(1)} points since the first recorded snapshot.`
          : "Your score is where it was at the first recorded snapshot.";

  // What there is to do, largest gain first: only the requirements that are still open.
  const toDo = (data.readiness.findings ?? [])
    .filter((f) => OPEN_STATUSES.has(f.status))
    .sort((a, b) => b.points - a.points)
    .slice(0, 6);
  const openTotal = (data.readiness.findings ?? []).filter((f) => OPEN_STATUSES.has(f.status)).length;
  // With no link to follow, the dimension with the most open requirements starts open, so the report shows its requirements at once.
  const firstOpenDimension = [...data.readiness.dimensions].sort((a, b) => b.applicable - b.counts.verified - (a.applicable - a.counts.verified))[0]?.key ?? null;

  const openFinding = (finding: ReadinessFinding) => {
    const criterion = data.readiness.criteria.find((x) => x.code === finding.criterion_code);
    if (criterion) setEditing(criterion);
  };

  const bandSpan = next ? next.min - band.min : 0;

  return (
    <div className="space-y-8">
      <PageHeader
        title="Business readiness report"
        description={
          <>
            <span className="font-semibold text-ink-2">{data.sme.company_name}</span>: {data.readiness.plain_summary || `your business scores ${sc.reported.toFixed(1)} out of 100 (${band.name} readiness).`}
          </>
        }
        meta={
          <>
            <Badge tone="teal">{band.name} readiness</Badge>
            {data.readiness.computed_on && <span className="font-mono text-xs text-ink-3">Recalculated {data.readiness.computed_on}</span>}
          </>
        }
        actions={
          <Button asChild>
            <Link href="/analysis">
              <Upload aria-hidden="true" />
              Upload evidence
            </Link>
          </Button>
        }
      />

      {/* The score, what it is made of, and where it has come from: the one dark analytical panel of the report */}
      <section className="panel-dark rounded-xl p-5 sm:p-7" aria-label="Your readiness score">
        <div className="grid gap-8 xl:grid-cols-12 xl:gap-10">
          <div className="xl:col-span-5">
            <div className="flex flex-wrap items-center gap-2.5">
              <h2 className="font-display text-base font-semibold text-white">Readiness score</h2>
              <Badge tone="on-dark">{band.name}</Badge>
            </div>
            <p className="mt-3 flex flex-wrap items-baseline gap-x-2.5">
              <span key={sc.reported} className="tnum m-fade font-display text-[64px] leading-none font-semibold tracking-[-0.03em] text-white">
                {sc.reported.toFixed(1)}
              </span>
              <span className="text-body text-on-dark-3">of 100</span>
            </p>
            <p className="mt-3 max-w-md text-sm leading-relaxed text-on-dark-2">
              {sc.applicable_criteria} requirements apply to your business. {c.verified} are verified with documents, {c.declared} are stated by you, and {c.needs_verification + c.missing + c.absent} are still open.
            </p>

            <div className="mt-5">
              <EvidenceBar
                size="lg"
                onDark
                total={sc.applicable_criteria}
                segments={[
                  { value: c.verified, tone: "success", label: "verified" },
                  { value: c.declared, tone: "declared", label: "self-declared" },
                  { value: c.needs_verification, tone: "warning", label: "needs review" },
                  { value: c.absent, tone: "danger", label: "not in place" },
                ]}
              />
              <BarLegend
                onDark
                className="mt-3"
                items={[
                  { tone: "success", label: <><span className="tnum font-semibold text-white">{c.verified}</span> verified</> },
                  { tone: "declared", label: <><span className="tnum font-semibold text-white">{c.declared}</span> self-declared</> },
                  { tone: "warning", label: <><span className="tnum font-semibold text-white">{c.needs_verification}</span> {c.needs_verification === 1 ? "needs" : "need"} review</> },
                  { tone: "danger", label: <><span className="tnum font-semibold text-white">{c.absent}</span> not in place</> },
                  { tone: "na", label: <><span className="tnum font-semibold text-white">{c.missing}</span> with no evidence yet</> },
                ]}
              />
            </div>

            <div className="mt-6 border-t border-white/10 pt-5">
              {next && bandSpan > 0 ? (
                <>
                  <p className="text-sm text-on-dark-2">
                    <span className="tnum font-semibold text-white">{next.points_to.toFixed(1)} points</span> to reach <span className="font-semibold text-white">{next.name}</span> ({next.min} and above)
                  </p>
                  <Meter value={sc.reported - band.min} max={bandSpan} tone="teal" size="md" onDark className="mt-2.5" label={`Progress from ${band.name} to ${next.name}`} />
                </>
              ) : (
                <p className="text-sm text-on-dark-2">Your business is in the highest band of this rubric.</p>
              )}
            </div>
          </div>

          <div className="space-y-5 sm:grid sm:grid-cols-2 sm:gap-6 sm:space-y-0 xl:col-span-7">
            <dl className="space-y-5">
              <div>
                <dt className="text-sm text-on-dark-2">Backed by confirmed documents</dt>
                <dd className="tnum mt-1 font-display text-2xl font-semibold text-white">{sc.demonstrated.toFixed(1)} points</dd>
                <dd className="mt-1 text-[13px] leading-snug text-on-dark-3">Full credit where a person confirmed the file.</dd>
              </div>
              <div>
                <dt className="text-sm text-on-dark-2">Stated by your business</dt>
                <dd className="tnum mt-1 font-display text-2xl font-semibold text-white">+{declaredCredit.toFixed(1)} points</dd>
                <dd className="mt-1 text-[13px] leading-snug text-on-dark-3">
                  {credit}% credit until a document is confirmed. {(sc.declared - declaredCredit).toFixed(1)} more points are there to gain.
                </dd>
              </div>
            </dl>

            <div className="min-w-0">
              <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
                <h3 className="text-sm font-semibold text-white">Readiness over time</h3>
                <ul className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-on-dark-2">
                  <li className="inline-flex items-center gap-1.5">
                    <span aria-hidden="true" className="h-0.5 w-4 rounded-full bg-teal-300" /> Overall score
                  </li>
                  <li className="inline-flex items-center gap-1.5">
                    <span aria-hidden="true" className="w-4 border-t-2 border-dashed border-white/70" /> Documents only
                  </li>
                </ul>
              </div>
              {chartData.length > 1 ? (
                <div className="mt-2 h-40 w-full min-w-0">
                  <ResponsiveContainer width="100%" height="100%">
                    <LineChart data={chartData} margin={{ top: 8, right: 12, bottom: 0, left: 0 }}>
                      <CartesianGrid stroke="rgba(255,255,255,0.08)" vertical={false} />
                      <XAxis dataKey="label" tick={AXIS_TICK} tickLine={false} axisLine={{ stroke: "rgba(255,255,255,0.14)" }} interval="equidistantPreserveStart" minTickGap={28} tickMargin={8} />
                      <YAxis domain={[0, 100]} tick={AXIS_TICK} tickLine={false} axisLine={false} width={34} ticks={[0, 25, 50, 75, 100]} />
                      <Tooltip contentStyle={TOOLTIP_STYLE} itemStyle={{ color: "#f5f6f4" }} cursor={{ stroke: "rgba(255,255,255,0.25)" }} />
                      <Line type="monotone" dataKey="reported" name="Overall score" stroke="#8fc8bf" strokeWidth={2.5} dot={{ r: 3, strokeWidth: 0, fill: "#8fc8bf" }} activeDot={{ r: 5 }} isAnimationActive={!reduced} animationDuration={700} animationEasing="ease-out" />
                      <Line type="monotone" dataKey="demonstrated" name="Documents only" stroke="rgba(245,246,244,0.75)" strokeWidth={1.5} strokeDasharray="5 4" dot={false} isAnimationActive={!reduced} animationDuration={700} animationEasing="ease-out" />
                    </LineChart>
                  </ResponsiveContainer>
                </div>
              ) : (
                <p className="mt-2 rounded-md border border-dashed border-white/15 px-4 py-6 text-center text-sm text-on-dark-3">There is only one snapshot so far. Confirm a document and the line starts here.</p>
              )}
              <p className="mt-2 text-xs leading-relaxed text-on-dark-3">{trend} Points marked “(sample)” are illustrative history for the demonstration business, not measurements.</p>
            </div>
          </div>
        </div>
      </section>

      {/* The five states, each with one meaning, and how the points add up: everything needed to read the report without technical knowledge */}
      <div className="grid items-start gap-6 xl:grid-cols-12">
        <section className="rounded-lg border border-line bg-surface px-5 py-4 xl:col-span-7" aria-label="What the statuses mean">
          <h2 className="sr-only">What the statuses mean</h2>
          <StatusKey className="sm:grid-cols-3" />
        </section>

        <Card className="xl:col-span-5">
          <CardBody className="p-5">
            <h2 className="font-display text-lg font-semibold leading-6 tracking-[-0.01em] text-ink">How your score is worked out</h2>
            <ol className="mt-3 space-y-2.5 text-sm leading-relaxed text-ink-2">
              <li className="flex gap-3">
                <span className="tnum flex size-6 shrink-0 items-center justify-center rounded-full bg-teal-50 font-mono text-xs font-medium text-teal-800" aria-hidden="true">
                  1
                </span>
                <span>Each of the {sc.applicable_criteria} requirements is worth points. The six business dimensions carry different weights.</span>
              </li>
              <li className="flex gap-3">
                <span className="tnum flex size-6 shrink-0 items-center justify-center rounded-full bg-teal-50 font-mono text-xs font-medium text-teal-800" aria-hidden="true">
                  2
                </span>
                <span>A requirement with a document a person confirmed earns all of its points.</span>
              </li>
              <li className="flex gap-3">
                <span className="tnum flex size-6 shrink-0 items-center justify-center rounded-full bg-teal-50 font-mono text-xs font-medium text-teal-800" aria-hidden="true">
                  3
                </span>
                <span>A requirement you state yourself earns {credit}% of its points until a document is confirmed. Having no information yet scores nothing, and is never read as a missing capability.</span>
              </li>
            </ol>
            <Methodology title="Methodology and weights" className="mt-4" summary={data.readiness.rules?.text}>
              <ul className="list-disc space-y-1 pl-4">
                <li>Points come from confirmed documents and from your own statements, weighted by business dimension.</li>
                {data.rubric?.note && <li>About this rubric: {data.rubric.note}</li>}
                {data.rubric?.version && <li>Rubric version {data.rubric.version}.</li>}
              </ul>
            </Methodology>
          </CardBody>
        </Card>
      </div>

      <div className="grid items-start gap-8 xl:grid-cols-12">
        <div className="min-w-0 space-y-4 xl:col-span-8">
          <SectionHeading
            title="Readiness by business dimension"
            description="Open a dimension to see its requirements, the documents behind them and who confirmed each one. Open a requirement to find evidence, attach a file or state its status yourself."
          />
          <ReadinessDimensionTable dimensions={data.readiness.dimensions} criteria={data.readiness.criteria} defaultExpandedKey={linked?.dimension ?? firstOpenDimension} onSelectCriterion={setEditing} />
        </div>

        <Card className="min-w-0 xl:col-span-4">
          <CardHeader>
            <CardTitle as="h2">What to do next</CardTitle>
            <Badge tone="neutral" className="tnum">
              {openTotal} open
            </Badge>
          </CardHeader>
          <CardBody className="pt-4">
            <p className="mb-3 text-sm leading-relaxed text-ink-3">The open requirements with the most points to gain, largest first. Each opens its review.</p>
            {toDo.length ? (
              <ol className="space-y-2">
                {toDo.map((finding, i) => {
                  const criterion = data.readiness.criteria.find((x) => x.code === finding.criterion_code);
                  return (
                    <li key={finding.criterion_code}>
                      <button
                        type="button"
                        disabled={!criterion}
                        onClick={() => openFinding(finding)}
                        className="group flex w-full items-start gap-3 rounded-md border border-line bg-canvas p-3 text-left outline-none transition-[border-color,box-shadow] duration-150 hover:border-line-3 hover:shadow-xs focus-visible:ring-2 focus-visible:ring-teal-500/50"
                      >
                        <span className="tnum mt-px flex size-6 shrink-0 items-center justify-center rounded-full bg-navy-900 font-mono text-xs font-medium text-white" aria-hidden="true">
                          {i + 1}
                        </span>
                        <span className="min-w-0 flex-1">
                          <span className="block text-sm font-semibold leading-snug text-ink group-hover:text-teal-800">{finding.criterion_name}</span>
                          <span className="mt-1.5 flex flex-wrap items-center gap-x-2.5 gap-y-1">
                            <StatusMark status={finding.status} size="xs" />
                            <span className="tnum font-mono text-xs font-medium text-teal-700">+{finding.points.toFixed(1)} points</span>
                            <span className="text-xs text-ink-3">· {finding.action}</span>
                          </span>
                        </span>
                        <ArrowRight className="mt-0.5 size-4 shrink-0 text-ink-4 transition-transform duration-150 group-hover:translate-x-0.5 group-hover:text-teal-700" aria-hidden="true" />
                      </button>
                    </li>
                  );
                })}
              </ol>
            ) : (
              <p className="rounded-md bg-success-tint px-4 py-5 text-sm text-success">Every applicable requirement is verified with a document.</p>
            )}
          </CardBody>
        </Card>
      </div>

      {editing && me && (
        <CriterionDialog key={editing.code} criterion={editing} smeId={me.id} canEdit={canEdit} accepts={accepts} sizeLabel={sizeLabel} onClose={() => setEditing(null)} onSaved={reload} />
      )}
    </div>
  );
}
