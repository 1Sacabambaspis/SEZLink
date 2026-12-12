"use client";

import { useState } from "react";
import { RotateCcw } from "lucide-react";
import { cn } from "@/lib/utils";
import { apiFetch, ApiError, useApi } from "@/lib/api";
import type { RetrievalEvaluation, SystemCapabilities } from "@/lib/types";
import { ActivityList, type ActivityItem } from "@/components/atlas/ActivityList";
import { Methodology } from "@/components/atlas/Methodology";
import { Badge, type BadgeTone } from "@/components/signal/Badge";
import { Card, CardBody, CardHeader, CardTitle } from "@/components/signal/Card";
import { LoadError, Notice, PageHeader, PageSkeleton } from "@/components/signal/Layout";
import { Button } from "@/components/ui/button";
import { toast } from "sonner";

interface SettingsResponse {
  rubric: {
    version: string;
    dimensions: Array<{ key: string; name: string; weight: number }>;
  };
  declared_credit: number;
  integrations: {
    llm_configured: boolean;
    llm_model: string | null;
    extraction_mode: string;
    embeddings_configured: boolean;
    embedding_provider: string;
    database_dialect: string;
    consortium_solver: string;
    document_intelligence?: SystemCapabilities["document_intelligence"];
    retrieval?: SystemCapabilities["retrieval"];
    knowledge_graph?: SystemCapabilities["knowledge_graph"];
    solver?: SystemCapabilities["solver"];
    language_model?: SystemCapabilities["language_model"];
  };
  user_role: string;
  can_edit: boolean;
}

interface AuditResponse {
  items: ActivityItem[];
}

interface EvalQuery {
  id: string;
  query: string;
  type: string;
  relevant_passages: number;
  rank_by_strategy: Record<string, { first_relevant_rank: number | null; found: number; of: number }>;
}

type Evaluation = Omit<RetrievalEvaluation, "per_query"> & { per_query: EvalQuery[] };

const STRATEGY_LABEL: Record<string, string> = {
  lexical: "Wording only",
  semantic: "Meaning only",
  hybrid: "Wording + meaning, merged by rank",
  hybrid_rerank: "Wording + meaning, merged and re-ordered",
};

const pct = (n: number) => `${(n * 100).toFixed(1)}%`;

/** The rubric's dimension weights. Its own component so the form starts from the saved values each time they change. */
function RubricWeights({ version, dimensions, canEdit, onSaved }: { version: string; dimensions: SettingsResponse["rubric"]["dimensions"]; canEdit: boolean; onSaved: () => Promise<void> }) {
  const [weights, setWeights] = useState<Record<string, number>>(() => Object.fromEntries(dimensions.map((d) => [d.key, d.weight])));
  const [saving, setSaving] = useState(false);
  const total = Object.values(weights).reduce((a, b) => a + (Number(b) || 0), 0);
  const balanced = total === 100;

  async function save() {
    if (total !== 100) {
      toast.error("Dimension weights must add up to 100%.");
      return;
    }
    setSaving(true);
    try {
      await apiFetch("/settings/rubric", { method: "PATCH", body: JSON.stringify({ weights }) });
      toast.success("Weights saved, and every readiness score recalculated with them");
      await onSaved();
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Could not save the weights");
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-baseline justify-between gap-3">
        <p className="text-sm leading-relaxed text-ink-2">Saved weights apply to every business, and all readiness scores are recalculated at once.</p>
        <Badge tone={balanced ? "success" : "danger"} className="tnum font-mono">
          Total {total}%
        </Badge>
      </div>
      {version && <p className="font-mono text-xs text-ink-3">Rubric version {version}</p>}
      <ul className="divide-y divide-line overflow-hidden rounded-md border border-line">
        {dimensions.map((d) => (
          <li key={d.key} className="flex items-center justify-between gap-4 px-4 py-2.5">
            <label htmlFor={`weight-${d.key}`} className="text-sm font-medium text-ink">
              {d.name}
            </label>
            <span className="flex items-center gap-2">
              <input
                id={`weight-${d.key}`}
                type="number"
                min={0}
                max={100}
                disabled={!canEdit}
                aria-label={`Weight of ${d.name}`}
                value={weights[d.key] ?? d.weight}
                onChange={(e) => setWeights((prev) => ({ ...prev, [d.key]: Number(e.target.value) }))}
                className="input input-sm tnum w-24 text-right font-mono disabled:opacity-60"
              />
              <span className="font-mono text-sm text-ink-3">%</span>
            </span>
          </li>
        ))}
      </ul>
      <Button onClick={() => void save()} disabled={!canEdit || saving || !balanced}>
        {saving ? "Saving…" : "Save weights"}
      </Button>
    </div>
  );
}

/**
 * The result of the labelled search check, exactly as the service measured it: every method side by side, the
 * questions none of them answered, and where one method succeeds and another fails.
 */
function SearchQualityCheck() {
  const { data, loading, error } = useApi<Evaluation>("/retrieval/evaluation");
  if (loading) {
    return (
      <div role="status" aria-label="Running the labelled search check">
        <span className="sr-only">Running the labelled search check…</span>
        <div className="progress-line w-48" />
      </div>
    );
  }
  if (error || !data) return <LoadError error={error} title="The search check could not run" />;

  const strategies = Object.keys(data.strategies);
  const text = (id: string) => data.per_query.find((q) => q.id === id)?.query ?? id;
  const best = (metric: keyof (typeof data.strategies)[string]) => Math.max(...strategies.map((s) => data.strategies[s][metric]));

  return (
    <div className="space-y-5">
      <p className="text-sm leading-relaxed text-ink-2">{data.label}</p>
      <div className="flex flex-wrap gap-2">
        <Badge tone="teal">{data.queries} labelled questions</Badge>
        <Badge tone="neutral">Top {data.k} passages</Badge>
        <Badge tone="neutral">
          {formatCount(data.corpus.passages)} passages · {formatCount(data.corpus.documents)} documents
        </Badge>
        <Badge tone={data.encoder_is_semantic_model ? "neutral" : "warning"}>{data.encoder_is_semantic_model ? "Meaning search: semantic model" : "Meaning search: fallback, not a semantic model"}</Badge>
      </div>

      <div className="scroll-thin overflow-x-auto rounded-md border border-line">
        <table className="w-full border-collapse text-left text-[13px]">
          <caption className="sr-only">Search quality by method, measured on the labelled questions</caption>
          <thead>
            <tr className="border-b border-line bg-surface-2 font-mono text-xs text-ink-3">
              <th scope="col" className="py-2.5 pr-3 pl-4 font-medium">Method</th>
              <th scope="col" className="px-3 py-2.5 text-right font-medium">Right passage in top {data.k}</th>
              <th scope="col" className="px-3 py-2.5 text-right font-medium">Mean reciprocal rank</th>
              <th scope="col" className="px-3 py-2.5 text-right font-medium">nDCG@{data.k}</th>
              <th scope="col" className="py-2.5 pr-4 pl-3 text-right font-medium">Right passage first</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-line">
            {strategies.map((s) => (
              <tr key={s} className={s === data.default_strategy ? "bg-teal-50/60" : undefined}>
                <td className="py-3 pr-3 pl-4">
                  <span className="font-semibold text-ink">{STRATEGY_LABEL[s] || s}</span>
                  {s === data.default_strategy && (
                    <Badge tone="teal" className="ml-2">
                      In use
                    </Badge>
                  )}
                </td>
                <td className={cn("tnum px-3 py-3 text-right font-mono", data.strategies[s].recall_at_k === best("recall_at_k") ? "font-semibold text-teal-800" : "text-ink-2")}>{pct(data.strategies[s].recall_at_k)}</td>
                <td className={cn("tnum px-3 py-3 text-right font-mono", data.strategies[s].mrr === best("mrr") ? "font-semibold text-teal-800" : "text-ink-2")}>{data.strategies[s].mrr.toFixed(3)}</td>
                <td className={cn("tnum px-3 py-3 text-right font-mono", data.strategies[s].ndcg_at_k === best("ndcg_at_k") ? "font-semibold text-teal-800" : "text-ink-2")}>{data.strategies[s].ndcg_at_k.toFixed(3)}</td>
                <td className={cn("tnum py-3 pr-4 pl-3 text-right font-mono", data.strategies[s].top1_rate === best("top1_rate") ? "font-semibold text-teal-800" : "text-ink-2")}>{pct(data.strategies[s].top1_rate)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="grid gap-4 sm:grid-cols-2">
        <div className="rounded-md border border-danger/25 bg-danger-tint p-4">
          <h3 className="text-sm font-semibold text-danger">Answered by no method ({data.failures.length})</h3>
          <p className="mt-1 text-[13px] leading-relaxed text-ink-2">Questions where the labelled passage did not appear in the top {data.k} under any method.</p>
          <ul className="mt-2 list-disc space-y-1 pl-4 text-[13px] text-ink-2">
            {data.failures.length === 0 && <li>None.</li>}
            {data.failures.map((f) => (
              <li key={f.id}>{f.query}</li>
            ))}
          </ul>
        </div>
        <div className="rounded-md border border-line bg-canvas p-4">
          <h3 className="text-sm font-semibold text-ink">Why both methods are used</h3>
          <ul className="mt-2 list-disc space-y-1.5 pl-4 text-[13px] leading-relaxed text-ink-2">
            <li>
              Found by meaning, missed by wording ({data.complementarity.missed_by_lexical_found_by_semantic.length}): {data.complementarity.missed_by_lexical_found_by_semantic.map(text).join("; ") || "none"}
            </li>
            <li>
              Found by wording, missed by meaning ({data.complementarity.missed_by_semantic_found_by_lexical.length}): {data.complementarity.missed_by_semantic_found_by_lexical.map(text).join("; ") || "none"}
            </li>
          </ul>
        </div>
      </div>

      <Methodology title="How these numbers are produced" summary="Each labelled question is searched with every method. A question counts as answered only when the method itself ranked the labelled passage in its results.">
        <ul className="list-disc space-y-1 pl-4">
          <li>
            <strong className="font-semibold text-ink">Right passage in the top {data.k}</strong>: the share of questions whose labelled passage appeared anywhere in the top {data.k}. <strong className="font-semibold text-ink">Right passage first</strong>: it
            appeared first. Both are shares of {data.queries} questions.
          </li>
          <li>
            <strong className="font-semibold text-ink">Mean reciprocal rank</strong> and <strong className="font-semibold text-ink">nDCG@{data.k}</strong> summarise how high the labelled passages sit, from 0 to 1.
          </li>
          <li>Meaning search uses {data.encoder}.</li>
          <li>The check is run on the documents currently stored, so the numbers move when documents are added. They describe this document set and nothing wider.</li>
        </ul>
      </Methodology>
    </div>
  );
}

function formatCount(n: number): string {
  return n.toLocaleString("en-MY");
}

const ROLE_LABEL: Record<string, string> = { owner: "Owner", admin: "Administrator", viewer: "Viewer" };

export default function SettingsPage() {
  const { data, loading, error, reload } = useApi<SettingsResponse>("/settings");
  const { data: audit, reload: reloadAudit } = useApi<AuditResponse>("/audit?limit=30");
  const [reseeding, setReseeding] = useState(false);

  async function reseed() {
    setReseeding(true);
    try {
      await apiFetch("/settings/reseed", { method: "POST" });
      toast.success("Demonstration dataset restored");
      await reload();
      await reloadAudit();
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Reseed failed");
    } finally {
      setReseeding(false);
    }
  }

  if (loading || !data) {
    return error ? (
      <LoadError error={error} title="Settings could not be loaded" onRetry={() => void reload()} className="max-w-xl" />
    ) : (
      <div className="space-y-6" role="status" aria-label="Loading">
        <span className="sr-only">Loading workspace settings…</span>
        <PageSkeleton figures={3} />
      </div>
    );
  }

  const di = data.integrations.document_intelligence;
  const retrieval = data.integrations.retrieval;
  const graph = data.integrations.knowledge_graph;
  const solver = data.integrations.solver;
  const lm = data.integrations.language_model;

  const services: Array<{ label: string; value: string; note?: string | null; tone: BadgeTone }> = [];
  if (di) services.push({ label: "Reading documents", value: di.configured ? `${di.engine_label} (connected)` : `${di.engine_label}, reading service not connected`, note: di.note, tone: di.configured ? "success" : "warning" });
  if (retrieval)
    services.push({
      label: "Finding passages",
      value: "Wording search and meaning search, combined",
      note: [retrieval.weights, `${retrieval.lexical} for wording`, `${retrieval.embedding.label} for meaning`, retrieval.fusion, retrieval.rerank, retrieval.minimum_match].filter(Boolean).join(". "),
      tone: "success",
    });
  if (graph) services.push({ label: "Relationship map", value: graph.storage_label, note: graph.role, tone: "success" });
  if (solver) services.push({ label: "Partner-plan calculation", value: solver.name, note: solver.role, tone: solver.available ? "success" : "danger" });
  if (lm) services.push({ label: "Language model", value: lm.configured ? String(lm.model || "Connected") : "Not connected", note: lm.note || `Used only for: ${lm.used_for.join("; ")}. Never used for: ${lm.never_used_for.join("; ")}.`, tone: lm.configured ? "success" : "neutral" });
  services.push({ label: "Data storage", value: data.integrations.database_dialect === "postgresql" ? "PostgreSQL" : "SQLite (local file)", tone: "neutral" });
  services.push({ label: "Credit for self-declared practices", value: `${Math.round(data.declared_credit * 100)}% of a documented requirement's points`, tone: "neutral" });

  return (
    <div className="space-y-8">
      <PageHeader
        title="Settings"
        description="See which services read documents, find passages, draw the relationship map and check partner plans; adjust readiness weights; review the activity log."
        meta={
          <Badge tone="neutral" className="font-mono capitalize">
            Signed in as {ROLE_LABEL[data.user_role] ?? data.user_role}
          </Badge>
        }
      />

      <div className="grid items-start gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle as="h2">Readiness weights</CardTitle>
          </CardHeader>
          <CardBody className="pt-4 space-y-5">
            <RubricWeights
              key={`${data.rubric.version}:${data.rubric.dimensions.map((d) => d.weight).join(",")}`}
              version={data.rubric.version}
              dimensions={data.rubric.dimensions}
              canEdit={data.can_edit}
              onSaved={async () => {
                await reload();
                await reloadAudit();
              }}
            />
            <div className="space-y-3 border-t border-line pt-5">
              {!data.can_edit && (
                <Notice tone="info" role="note">
                  Switch to the <strong className="font-semibold">administrator</strong> role in the account menu to adjust weights or reset the demonstration dataset.
                </Notice>
              )}
              <Button variant="secondary" disabled={!data.can_edit || reseeding} onClick={() => void reseed()}>
                <RotateCcw className={cn("size-4", reseeding && "animate-spin")} aria-hidden="true" /> {reseeding ? "Restoring…" : "Reset demonstration dataset"}
              </Button>
            </div>
          </CardBody>
        </Card>

        {/* Services in use. Nothing here exposes a secret. */}
        <Card className="overflow-hidden">
          <CardHeader>
            <CardTitle as="h2">Services in use</CardTitle>
          </CardHeader>
          <CardBody className="pt-4">
            <p className="mb-3 text-sm leading-relaxed text-ink-3">What actually runs behind each part of SEZLink, as configured for this installation.</p>
            <ul className="divide-y divide-line overflow-hidden rounded-md border border-line">
              {services.map((row) => (
                <li key={row.label} className="space-y-1.5 px-4 py-3.5">
                  <div className="font-mono text-xs tracking-[0.04em] text-ink-3 uppercase">{row.label}</div>
                  {/* The value sits under its label so a long one wraps without being pushed to the right edge. */}
                  <div className="flex items-start gap-2 text-sm leading-snug font-medium text-ink">
                    <span aria-hidden="true" className={cn("mt-[0.45rem] inline-block size-2 shrink-0 rounded-full", row.tone === "success" ? "bg-success" : row.tone === "warning" ? "bg-warning-bar" : row.tone === "danger" ? "bg-danger" : "bg-line-3")} />
                    <span>{row.value}</span>
                  </div>
                  {row.note && <p className="text-[13px] leading-relaxed text-ink-2">{row.note}</p>}
                </li>
              ))}
            </ul>
          </CardBody>
        </Card>
      </div>

      <Card className="overflow-hidden">
        <CardHeader className="pb-0">
          <CardTitle as="h2">Search quality check</CardTitle>
        </CardHeader>
        <CardBody className="pt-4">
          <SearchQualityCheck />
        </CardBody>
      </Card>

      {/* Activity log: what was done, in words, with the technical record kept beside each entry */}
      <Card id="audit" className="scroll-mt-24 overflow-hidden">
        <CardHeader className="pb-0">
          <CardTitle as="h2">Recent activity</CardTitle>
        </CardHeader>
        <CardBody className="pt-4">
          <p className="mb-2 text-sm leading-relaxed text-ink-3">What was done in this workspace, most recent first. Each entry keeps the technical record it was written from; times come from the server&apos;s clock.</p>
          <ActivityList items={audit?.items ?? []} technical empty="Nothing has been recorded yet." />
        </CardBody>
      </Card>
    </div>
  );
}
