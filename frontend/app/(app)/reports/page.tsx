"use client";

import { useState } from "react";
import { Download, Printer } from "lucide-react";
import { apiUrl, formatNumber, formatRM, useApi } from "@/lib/api";
import type { ConsortiumPlan, ReadinessPayload, SMESummary } from "@/lib/types";
import { Badge } from "@/components/signal/Badge";
import { LoadError, PageHeader } from "@/components/signal/Layout";
import { StatusMark } from "@/components/signal/StatusMark";
import { Button } from "@/components/ui/button";

interface ReportPreviewResponse {
  sme: SMESummary;
  readiness: ReadinessPayload;
  matches: Array<{
    id: number;
    code: string;
    title: string;
    district_name: string;
    fit: number;
    mandatory_met: number;
    mandatory_total: number;
    status_label: string;
  }>;
  consortium: {
    opportunity_code: string;
    opportunity_title: string;
    required: number;
    unit: string;
    plans: ConsortiumPlan[];
  } | null;
  disclaimer: string;
}

const TH = "py-2 pr-3 pl-5 font-medium sm:first:pl-5";
const TD = "py-2.5 pr-3 pl-5";

export default function ReportsPage() {
  const [includeConsortium, setIncludeConsortium] = useState(true);
  const [includeEvidence, setIncludeEvidence] = useState(true);

  const { data, loading, error } = useApi<ReportPreviewResponse>(`/reports/readiness?include_consortium=${includeConsortium}`);

  const docxHref = apiUrl(`/reports/readiness.docx?include_consortium=${includeConsortium}&include_evidence=${includeEvidence}`);

  return (
    <div className="space-y-6">
      <div className="no-print">
        <PageHeader
          title="Export report"
          description="Download a shareable Word briefing for buyers, banks or consortium partners, or print a clean PDF copy from your browser. Below is what the report contains."
          actions={
            <>
              <label className="inline-flex h-11 cursor-pointer items-center gap-2 rounded-md border border-line-3 bg-surface px-3.5 text-sm font-medium whitespace-nowrap text-ink-2">
                <input type="checkbox" checked={includeConsortium} onChange={(e) => setIncludeConsortium(e.target.checked)} className="size-4 accent-teal-600" />
                Include consortium plans
              </label>
              <label className="inline-flex h-11 cursor-pointer items-center gap-2 rounded-md border border-line-3 bg-surface px-3.5 text-sm font-medium whitespace-nowrap text-ink-2">
                <input type="checkbox" checked={includeEvidence} onChange={(e) => setIncludeEvidence(e.target.checked)} className="size-4 accent-teal-600" />
                Include full requirement register
              </label>
              <Button size="lg" asChild>
                <a href={docxHref}>
                  <Download className="size-4" aria-hidden="true" /> Download Word (.docx)
                </a>
              </Button>
              <Button variant="secondary" size="lg" onClick={() => window.print()}>
                <Printer className="size-4" aria-hidden="true" /> Print / Save PDF
              </Button>
            </>
          }
        />
      </div>

      {loading || !data ? (
        error ? (
          <div className="no-print max-w-xl">
            <LoadError error={error} title="The report could not be prepared" />
          </div>
        ) : (
          <div className="no-print mx-auto max-w-[920px]" role="status" aria-label="Preparing the report">
            <span className="sr-only">Preparing the report…</span>
            <div className="skeleton m-rise h-[560px]" />
          </div>
        )
      ) : (
        <article className="mx-auto max-w-[920px] space-y-8 rounded-lg border border-line bg-surface p-6 shadow-xs sm:p-10">
          <header className="flex flex-wrap items-start justify-between gap-4 border-b-2 border-navy-900 pb-5">
            <div>
              <p className="font-mono text-xs tracking-[0.06em] text-teal-700 uppercase">SEZLink · Business Readiness &amp; Opportunity Dossier</p>
              <h2 className="mt-1 font-display text-2xl font-semibold tracking-[-0.015em] text-ink sm:text-3xl">{data.sme.company_name}</h2>
              <p className="mt-1 font-mono text-xs text-ink-3">
                {data.sme.code} · {data.sme.sector} · {data.sme.district_name}, Johor
              </p>
            </div>
            <div className="text-right">
              <p className="tnum font-display text-4xl font-semibold text-ink">
                {data.readiness.scores.reported.toFixed(1)}
                <span className="text-base font-normal text-ink-3"> / 100</span>
              </p>
              <div className="mt-1.5">
                <Badge tone="dark">{data.readiness.band.name} readiness</Badge>
              </div>
            </div>
          </header>

          <p className="rounded-md border border-line-2 bg-canvas px-4 py-3.5 text-sm leading-relaxed text-ink-2">
            {data.readiness.plain_summary || data.disclaimer}
            {data.sme.is_demo ? " Note: this profile is part of the synthetic demonstration dataset." : ""}
          </p>

          <section className="space-y-3">
            <h3 className="border-b border-line pb-2 font-display text-base font-semibold text-ink">1. Readiness score by business dimension</h3>
            <div className="scroll-thin overflow-x-auto">
              <table className="w-full border-collapse text-left text-[13px]">
                <thead>
                  <tr className="border-b border-line font-mono text-xs text-ink-3">
                    <th scope="col" className={`${TH} font-medium`}>Business dimension</th>
                    <th scope="col" className={`${TH} text-right font-medium`}>Weight</th>
                    <th scope="col" className={`${TH} text-right font-medium`}>From documents</th>
                    <th scope="col" className={`${TH} text-right font-medium`}>Overall score</th>
                    <th scope="col" className={`${TH} pr-5 text-right font-medium`}>Verified</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-line">
                  {data.readiness.dimensions.map((d) => (
                    <tr key={d.key}>
                      <td className={`${TD} font-semibold text-ink`}>{d.name}</td>
                      <td className={`${TD} tnum text-right font-mono text-ink-2`}>{d.weight}%</td>
                      <td className={`${TD} tnum text-right font-mono text-success`}>{d.demonstrated.toFixed(1)}</td>
                      <td className={`${TD} tnum text-right font-mono font-semibold text-ink`}>{d.reported.toFixed(1)}</td>
                      <td className={`${TD} tnum pr-5 text-right font-mono text-ink-2`}>
                        {d.counts.verified} of {d.applicable}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>

          <section className="space-y-3">
            <h3 className="border-b border-line pb-2 font-display text-base font-semibold text-ink">2. Matched industrial opportunities</h3>
            <div className="scroll-thin overflow-x-auto">
              <table className="w-full border-collapse text-left text-[13px]">
                <thead>
                  <tr className="border-b border-line font-mono text-xs text-ink-3">
                    <th scope="col" className={`${TH} hidden font-medium sm:table-cell`}>Code</th>
                    <th scope="col" className={`${TH} font-medium`}>Opportunity</th>
                    <th scope="col" className={`${TH} hidden font-medium sm:table-cell`}>District</th>
                    <th scope="col" className={`${TH} text-right font-medium`}>Mandatory met</th>
                    <th scope="col" className={`${TH} pr-5 text-right font-medium`}>Match</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-line">
                  {data.matches.map((m) => (
                    <tr key={m.id}>
                      <td className={`${TD} hidden font-mono whitespace-nowrap text-ink-2 sm:table-cell`}>{m.code}</td>
                      <td className={`${TD} font-medium text-ink`}>
                        {m.title}
                        {/* A phone screen has no room for the code's own column, so it sits under the title there. */}
                        <span className="mt-0.5 block font-mono text-xs font-normal text-ink-3 sm:hidden">{m.code}</span>
                      </td>
                      <td className={`${TD} hidden text-ink-2 sm:table-cell`}>{m.district_name}</td>
                      <td className={`${TD} tnum text-right font-mono whitespace-nowrap text-ink-2`}>
                        {m.mandatory_met} of {m.mandatory_total}
                      </td>
                      <td className={`${TD} tnum pr-5 text-right font-mono font-semibold text-ink`}>{Math.round(m.fit)}%</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>

          {includeConsortium && data.consortium && (
            <section className="space-y-3">
              <h3 className="border-b border-line pb-2 font-display text-base font-semibold text-ink">3. Partner consortium options ({data.consortium.opportunity_code})</h3>
              <div className="divide-y divide-line">
                {data.consortium.plans.map((p) => (
                  <div key={p.objective} className="flex flex-wrap items-baseline justify-between gap-2 py-3 text-[13px]">
                    <div className="min-w-0">
                      <span className="font-semibold text-ink">{p.objective_label}</span>
                      <span className="ml-2 text-ink-2">{p.summary}</span>
                      <span className="ml-2 font-mono text-xs text-ink-3">{p.verdict_label || p.feasibility_label}</span>
                    </div>
                    <div className="tnum font-mono text-ink">
                      {formatNumber(p.total_capacity)} {(data.consortium?.unit || "units/month").replace("/", " per ")} · {formatRM(p.estimated_cost)} per month
                    </div>
                  </div>
                ))}
              </div>
            </section>
          )}

          {includeEvidence && (
            <section className="space-y-3">
              <h3 className="border-b border-line pb-2 font-display text-base font-semibold text-ink">{includeConsortium ? "4." : "3."} Supporting evidence register</h3>
              <div className="scroll-thin overflow-x-auto">
                <table className="w-full border-collapse text-left text-[13px]">
                  <thead>
                    <tr className="border-b border-line font-mono text-xs text-ink-3">
                      <th scope="col" className={`${TH} font-medium`}>Requirement</th>
                      <th scope="col" className={`${TH} font-medium`}>Status</th>
                      <th scope="col" className={`${TH} pr-5 font-medium`}>Supporting document or note</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-line">
                    {data.readiness.criteria.map((c) => {
                      const ev = c.evidence?.[0];
                      return (
                        <tr key={c.code}>
                          <td className={`${TD} font-medium text-ink`}>{c.name}</td>
                          <td className={TD}>
                            <StatusMark status={c.status} label={c.status_label} size="xs" />
                          </td>
                          <td className={`${TD} pr-5 text-ink-2`}>{ev?.document_name ? `${ev.document_name}${ev.page ? ` (page ${ev.page})` : ""}` : c.reason || "—"}</td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </section>
          )}

          <footer className="border-t border-line pt-4 text-xs leading-relaxed text-ink-3">{data.disclaimer}</footer>
        </article>
      )}
    </div>
  );
}
