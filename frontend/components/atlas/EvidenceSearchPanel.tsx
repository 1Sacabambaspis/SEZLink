"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { Check, CheckCircle2, Search, X } from "lucide-react";
import { cn } from "@/lib/utils";
import { apiFetch, ApiError, describeSource } from "@/lib/api";
import type { SearchHit, SearchResponse, SearchSignal, SourceRef } from "@/lib/types";
import { Badge, type BadgeTone } from "@/components/signal/Badge";
import { Field } from "@/components/signal/Field";
import { Notice } from "@/components/signal/Layout";
import { Button } from "@/components/ui/button";
import { toast } from "sonner";
import { FactList, Methodology } from "./Methodology";
import { SourceReference } from "./SourceReference";

/** What the search is meant to find evidence for: one buyer requirement, or one readiness requirement. */
export type SearchTarget =
  | { kind: "requirement"; id: number; name: string; description?: string | null; /** False when a person must decide; true when the engine checks the business's records. */
    hasRule: boolean }
  | { kind: "criterion"; code: string; name: string };

export interface DecisionOutcome {
  decision: "supports" | "does_not_support";
  summary: string;
  readiness?: number | null;
  source?: SourceRef | null;
}

const SIGNAL: Record<SearchSignal, { label: string; tone: BadgeTone }> = {
  both: { label: "Wording + meaning", tone: "teal" },
  lexical: { label: "Wording only", tone: "neutral" },
  semantic: { label: "Meaning only", tone: "neutral" },
  none: { label: "Weak match", tone: "warning" },
};

/**
 * Search the documents for passages about a requirement, see why each passage came back, open it at its source, and
 * — where a person is allowed to decide — record that decision.
 *
 * Searching never changes a score. Only the confirm and decline actions do, and each of them records who decided
 * and on which document.
 */
export function EvidenceSearchPanel({
  target,
  initialQuery = "",
  autoSearch = false,
  readOnly = false,
  onDecision,
  onOpenSource,
  className,
  embedded = false,
}: {
  target?: SearchTarget | null;
  initialQuery?: string;
  autoSearch?: boolean;
  readOnly?: boolean;
  onDecision?: (outcome: DecisionOutcome) => void | Promise<void>;
  /** Opens a hit's source in place (in a workspace that already shows files). Without it, the source opens in a new tab. */
  onOpenSource?: (source: SourceRef) => void;
  className?: string;
  /** Inside a dialog, where the panel sits on a surface of its own: no border of its own. */
  embedded?: boolean;
}) {
  const [query, setQuery] = useState(initialQuery);
  const [note, setNote] = useState("");
  const [result, setResult] = useState<SearchResponse | null>(null);
  const [searching, setSearching] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [outcome, setOutcome] = useState<DecisionOutcome | null>(null);
  const [expanded, setExpanded] = useState<number | null>(null);
  const [showAll, setShowAll] = useState(false);

  const targetName = target?.name || "";
  const canDecide = Boolean(target) && !readOnly;
  const canConfirmFromPassage = canDecide && (target?.kind === "criterion" || (target?.kind === "requirement" && !target.hasRule));
  const canDecline = canDecide && target?.kind === "requirement" && !target.hasRule;

  const [seenQuery, setSeenQuery] = useState(initialQuery);
  if (initialQuery !== seenQuery) {
    setSeenQuery(initialQuery);
    setQuery(initialQuery);
  }

  useEffect(() => {
    if (autoSearch && initialQuery.trim().length >= 3) void runSearch(initialQuery);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [autoSearch, initialQuery, target?.kind, "id" in (target || {}) ? (target as { id?: number }).id : (target as { code?: string })?.code]);

  async function runSearch(q: string = query) {
    const trimmed = q.trim();
    if (trimmed.length < 3) {
      setError("Enter at least three characters to search.");
      return;
    }
    setSearching(true);
    setError(null);
    try {
      const res = await apiFetch<SearchResponse>("/evidence/search", {
        method: "POST",
        body: JSON.stringify({ query: trimmed, k: 8, ...(target ? { document_type: "evidence" } : {}) }),
      });
      setResult(res);
      setOutcome(null);
      setExpanded(null);
      setShowAll(false);
    } catch (e) {
      setResult(null);
      setError(e instanceof ApiError ? e.message : "The search could not be run.");
    } finally {
      setSearching(false);
    }
  }

  function finish(next: DecisionOutcome) {
    setOutcome(next);
    toast.success(next.decision === "supports" ? "Recorded as met after your review" : "Recorded as not met");
    void onDecision?.(next);
  }

  async function confirmFromPassage(hit: SearchHit) {
    if (!target || !canConfirmFromPassage) return;
    setBusy(String(hit.chunk.chunk_id));
    try {
      const res = await apiFetch<{ readiness?: { scores?: { reported?: number } } }>("/evidence/confirm", {
        method: "POST",
        body: JSON.stringify({
          document_id: hit.source.document_id,
          chunk_id: hit.chunk.chunk_id,
          decision: "supports",
          note: note.trim() || null,
          ...(target.kind === "requirement" ? { requirement_id: target.id } : { criterion_code: target.code }),
        }),
      });
      const where = describeSource(hit.source);
      finish({
        decision: "supports",
        source: hit.source,
        readiness: res.readiness?.scores?.reported ?? null,
        summary: `Recorded: “${targetName}” is met after your review, on the strength of ${where} of ${hit.source.document_name}. Your name and today's date are attached to this decision.`,
      });
    } catch (e) {
      toast.error(e instanceof ApiError ? e.message : "Could not record this decision");
    } finally {
      setBusy(null);
    }
  }

  async function decide(decision: "supports" | "does_not_support") {
    if (!target || target.kind !== "requirement" || !canDecline) return;
    setBusy(decision);
    try {
      const res = await apiFetch<{ readiness?: { scores?: { reported?: number } } }>("/evidence/review", {
        method: "POST",
        body: JSON.stringify({ requirement_id: target.id, decision, note: note.trim() || null }),
      });
      finish({
        decision,
        readiness: res.readiness?.scores?.reported ?? null,
        summary:
          decision === "supports"
            ? `Recorded: “${targetName}” is met, on your judgement as the business owner. No document is attached to this decision.`
            : `Recorded: “${targetName}” is not met, on your judgement as the business owner. It now shows as a gap to close.`,
      });
    } catch (e) {
      toast.error(e instanceof ApiError ? e.message : "Could not record this decision");
    } finally {
      setBusy(null);
    }
  }

  const suggestions = !result && !searching && canDecide && query.trim().length < 3;

  return (
    <section className={cn("min-w-0 rounded-lg", embedded ? "bg-canvas" : "border border-line bg-surface", className)} aria-label="Search your documents for evidence">
      <div className="space-y-1 px-4 pt-4">
        <h3 className="font-display text-base font-semibold text-ink">Find supporting evidence in your documents</h3>
        <p className="text-sm leading-relaxed text-ink-3">
          {target
            ? `Searches the documents your business has uploaded for passages about “${targetName}”. Each result says why it was found and where it sits in the file.`
            : "Searches your documents and the public tenders. Each result says why it was found and where it sits in the file."}
        </p>
      </div>

      <form
        className="flex gap-2 px-4 pt-3"
        onSubmit={(e) => {
          e.preventDefault();
          void runSearch();
        }}
      >
        <input type="search" value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Describe what you are looking for…" aria-label="Search your documents" className="input min-w-0 flex-1" />
        <Button type="submit" disabled={searching} className="h-[2.75rem]">
          <Search className="size-4" aria-hidden="true" /> {searching ? "Searching…" : "Search"}
        </Button>
      </form>

      {canDecide && <p className="px-4 pt-2.5 text-xs leading-relaxed text-ink-3">Searching changes nothing. Your score changes only when you confirm or decline below, and each decision is recorded with your name.</p>}

      {target?.kind === "requirement" && target.hasRule && canDecide && (
        <Notice tone="info" role="note" className="mx-4 mt-3">
          This requirement is checked against your business records automatically, so it cannot be marked as met from a passage. Use the results to find a document, then
          confirm the underlying record in your{" "}
          <Link href="/readiness" className="font-semibold text-teal-700 underline">
            readiness report
          </Link>
          .
        </Notice>
      )}

      {canDecline && (
        <div className="mx-4 mt-4 space-y-3">
          <Field label="Note for the record" htmlFor="review-note" hint="Optional.">
            <input id="review-note" value={note} onChange={(e) => setNote(e.target.value)} maxLength={500} placeholder="e.g. We do this on every order, see job file." className="input" />
          </Field>
          <div className="flex flex-wrap gap-2.5">
            <Button variant="secondary" disabled={Boolean(busy)} onClick={() => void decide("supports")} className="h-[2.75rem]">
              <Check className="size-4" aria-hidden="true" /> We meet this (no document to attach)
            </Button>
            <Button variant="danger-ghost" disabled={Boolean(busy)} onClick={() => void decide("does_not_support")} className="h-[2.75rem]">
              <X className="size-4" aria-hidden="true" /> We don&apos;t meet this
            </Button>
          </div>
        </div>
      )}

      {error && (
        <Notice tone="warning" role="alert" className="mx-4 mt-3">
          {error}
        </Notice>
      )}
      {suggestions && <p className="px-4 pt-3 text-xs leading-relaxed text-ink-3">Tip: use the words a document would use, or describe the idea in your own words. Both are searched.</p>}

      {result && (
        <div className="space-y-3 px-4 py-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="text-sm text-ink-2">
              Searched <span className="tnum font-semibold text-ink">{result.meta.passages_searched}</span> passages from <span className="tnum font-semibold text-ink">{result.meta.documents_searched}</span> documents.
              {result.hits.length === 0 && " Nothing matched."}
            </p>
            <Methodology
              title="How results are ranked"
              className="w-full sm:w-auto"
              summary="Every result says which method found it: an exact-wording search, a meaning search, or both. The two lists are merged by rank, then the leading results are re-ordered by how much of your question they contain."
            >
              <FactList
                facts={[
                  ["Wording search", result.meta.lexical || "—"],
                  ["Meaning search", result.meta.semantic_is_model ? result.meta.semantic : `${result.meta.semantic || "not used"} (fallback: not a meaning model)`],
                  ["Combined by", result.meta.fusion || "One method only"],
                  ["Re-ordered", result.meta.rerank ? "By how much of the question each passage contains, and exact matches for numbers and certificate references" : "No"],
                  ["What counts as a wording match", result.meta.minimum_match || "Any shared word"],
                  ["Method weights", "Equal"],
                ]}
              />
            </Methodology>
          </div>

          <ul className="space-y-2.5">
            {(showAll ? result.hits : result.hits.slice(0, 3)).map((hit) => {
              const isOpen = expanded === hit.rank;
              const confirming = busy === String(hit.chunk.chunk_id);
              const relevant = hit.signal !== "none";
              return (
                <li key={hit.chunk.chunk_id} className={cn("rounded-md border bg-canvas p-3.5", relevant ? "border-line" : "border-dashed border-line-2")}>
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <p className="min-w-0 flex-1 text-sm leading-snug font-medium text-ink basis-60">{hit.explanation}</p>
                    <Badge tone={SIGNAL[hit.signal].tone}>{SIGNAL[hit.signal].label}</Badge>
                  </div>
                  <blockquote className="mt-2 border-l-2 border-teal-400 pl-3 text-sm leading-relaxed text-ink-2 italic">
                    <span className={cn(!isOpen && "line-clamp-3")}>{hit.chunk.text}</span>
                    {hit.chunk.text.length > 220 && (
                      <button type="button" onClick={() => setExpanded(isOpen ? null : hit.rank)} className="ml-1.5 rounded-sm font-sans text-[13px] font-medium text-teal-700 not-italic hover:underline">
                        {isOpen ? "Show less" : "Show the full passage"}
                      </button>
                    )}
                  </blockquote>
                  <div className="mt-2.5 flex flex-wrap items-center justify-between gap-2">
                    <SourceReference source={hit.source} showDocument onOpen={onOpenSource ? () => onOpenSource(hit.source) : undefined} />
                    {canConfirmFromPassage && relevant && (
                      <Button size="sm" disabled={Boolean(busy)} onClick={() => void confirmFromPassage(hit)}>
                        <CheckCircle2 className="size-4" aria-hidden="true" />
                        {confirming ? "Recording…" : "Yes — this shows we meet it"}
                      </Button>
                    )}
                  </div>
                </li>
              );
            })}
          </ul>
          {result.hits.length > 3 && (
            <button type="button" onClick={() => setShowAll(!showAll)} className="w-full rounded-md border border-dashed border-line-3 py-2 text-sm font-medium text-teal-700 transition-colors duration-150 hover:border-teal-400 hover:bg-teal-50">
              {showAll ? "Show only the leading results" : `Show ${result.hits.length - 3} more result${result.hits.length - 3 === 1 ? "" : "s"}`}
            </button>
          )}
        </div>
      )}

      {outcome && (
        <Notice tone="success" role="status" className="mx-4 mb-4">
          <p>{outcome.summary}</p>
          {typeof outcome.readiness === "number" && (
            <p className="tnum mt-1 font-mono text-xs text-ink">
              Readiness score now {outcome.readiness.toFixed(1)} / 100
            </p>
          )}
          {outcome.source && <SourceReference source={outcome.source} showDocument onOpen={onOpenSource ? () => onOpenSource(outcome.source as SourceRef) : undefined} />}
        </Notice>
      )}
    </section>
  );
}
