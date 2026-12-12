"use client";

import { AlertTriangle, ScanLine } from "lucide-react";
import { cn } from "@/lib/utils";
import { formatNumber } from "@/lib/api";
import type { DocumentDetail, PipelineStep } from "@/lib/types";
import { Badge, type BadgeTone } from "@/components/signal/Badge";
import { Notice } from "@/components/signal/Layout";
import { FactList, Methodology } from "./Methodology";

function seconds(s: number | null): string {
  if (s === null || s === undefined) return "";
  return s < 0.05 ? "<0.05 s" : `${s.toFixed(2)} s`;
}

function unitLabel(doc: DocumentDetail): string {
  const n = doc.page_count;
  if (!n) return "unpaginated";
  if (doc.source_kind === "xlsx") return `${n} ${n === 1 ? "worksheet" : "worksheets"}`;
  if (doc.source_kind === "docx") return `${n} ${n === 1 ? "page unit" : "page units"}`;
  return `${n} ${n === 1 ? "page" : "pages"}`;
}

/** The state of one processing step, in the colour of its one meaning. */
const DOT: Record<PipelineStep["status"], string> = {
  done: "bg-success",
  running: "bg-warning-bar animate-pulse",
  pending: "border border-line-3 bg-surface",
  failed: "bg-danger",
  skipped: "bg-na/40",
};

const STEP_WORD: Record<PipelineStep["status"], string> = {
  done: "Done",
  running: "In progress",
  pending: "Waiting",
  failed: "Failed",
  skipped: "Skipped",
};

const STEP_TEXT: Record<PipelineStep["status"], string> = {
  done: "text-ink",
  running: "text-ink",
  pending: "text-ink-3",
  failed: "text-danger",
  skipped: "text-ink-3",
};

const LABEL_BADGE: BadgeTone = "neutral";

/**
 * How a file was read and what processing actually did: the reader, each step, and the time each one took. Every
 * number here was measured when the file was processed; nothing is scripted.
 */
export function PipelineSteps({ doc, defaultOpen = false }: { doc: DocumentDetail; defaultOpen?: boolean }) {
  const reader = doc.reader;
  const azure = reader.engine === "azure_di";
  const steps = doc.progress.steps;
  const structure = doc.document_structure;
  const failed = doc.processing_status === "failed";
  const explained = steps.filter((s) => s.status === "done" && s.detail);
  const notes = doc.progress.notes;
  const keyFields = Object.entries(structure?.key_fields ?? {});
  const working = steps.some((s) => s.status === "running");

  return (
    <div className="rounded-lg border border-line bg-surface" data-testid="pipeline-steps">
      <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-2 px-4 py-3">
        <div className="flex flex-wrap items-center gap-2 text-sm">
          <ScanLine className={cn("size-4", azure ? "text-teal-700" : "text-ink-3")} aria-hidden="true" />
          <span className="font-semibold text-ink">Read with {reader.engine_label}</span>
          <Badge tone={LABEL_BADGE}>{azure ? "Reading service" : "Local reader"}</Badge>
          {reader.fallback && <Badge tone="warning">Service unavailable · read locally</Badge>}
          {failed && <Badge tone="danger">Processing failed</Badge>}
          {working && <Badge tone="warning">Still processing</Badge>}
        </div>
        <span className="font-mono text-xs text-ink-3">
          {reader.model || "reader"} · {unitLabel(doc)}
          {doc.chunk_count ? ` · ${formatNumber(doc.chunk_count)} passages` : ""}
        </span>
      </div>

      <ol className="grid gap-px border-t border-line bg-line sm:grid-cols-3 xl:grid-cols-6" aria-label="Processing steps">
        {steps.map((s) => (
          <li key={s.step} className={cn("bg-surface px-4 py-2.5", s.status === "running" && "bg-warning-tint")}>
            <div className="flex items-center gap-2">
              <span className={cn("size-2 shrink-0 rounded-full", DOT[s.status])} aria-hidden="true" />
              <span className={cn("text-[13px] font-semibold", STEP_TEXT[s.status])}>{s.label}</span>
            </div>
            <div className={cn("mt-0.5 pl-4 font-mono text-xs tnum", s.status === "pending" || s.status === "skipped" ? "text-ink-4" : "text-ink-3")}>
              {s.status === "done" ? seconds(s.seconds) : STEP_WORD[s.status]}
            </div>
          </li>
        ))}
      </ol>

      {reader.fallback && (
        <Notice tone="warning" role="note" className="rounded-none border-x-0 border-b-0">
          {reader.fallback.label}
        </Notice>
      )}
      {doc.progress.error && (
        <Notice tone="danger" role="alert" className="rounded-none border-x-0 border-b-0">
          {doc.progress.error}
        </Notice>
      )}

      <Methodology
        title="Technical details of this read"
        defaultOpen={defaultOpen}
        className="rounded-b-lg rounded-t-none border-0 border-t border-line"
        summary={
          azure
            ? "A reading service examined this file. What it extracted is shown for review; none of it is treated as verified until you confirm it."
            : "This file was read from the text it already contains. Nothing was guessed where the file had no text."
        }
      >
        <FactList
          facts={[
            ["Reader", reader.engine_label],
            ["Model", reader.models_used.length ? reader.models_used.join(" + ") : reader.model || "—"],
            ["Service API version", structure?.api_version || "—"],
            [
              "Word recognition confidence",
              reader.ocr_confidence
                ? `Mean ${reader.ocr_confidence.mean.toFixed(2)}, lowest page ${reader.ocr_confidence.min.toFixed(2)}, over ${formatNumber(reader.ocr_confidence.words)} words. This is how clearly the service read the words, not whether they are true.`
                : "Not measured. The local reader does not estimate how well it recognised words.",
            ],
            ["Tables found", structure?.tables?.length ? `${structure.tables.length} (page ${structure.tables.map((t) => (t.page ?? "?")).join(", ")})` : "None reported"],
            [
              "Cell references",
              structure?.cell_references || (doc.source_kind === "xlsx" ? "Read from the workbook itself" : "Not applicable to this file type"),
            ],
            ["Text passages stored", String(doc.chunk_count)],
            ["Source references", "Each passage keeps its page, worksheet row or paragraph so any statement can be traced back."],
          ]}
        />
        {keyFields.length > 0 && (
          <div className="space-y-2 pt-2">
            <p className="font-mono text-xs font-medium tracking-[0.04em] text-ink-3 uppercase">Fields read from the contract header</p>
            <p>
              Read by the reading service from the file&apos;s own text. Each is what the service saw, with the service&apos;s own confidence: none of them is verified.
            </p>
            <FactList
              facts={keyFields.map(([name, field]) => [
                name.replace(/_/g, " "),
                `${String(field.value)}${field.confidence != null ? ` · service confidence ${field.confidence.toFixed(2)}` : " · no confidence estimate"}${field.page != null ? ` · page ${field.page}` : ""}`,
              ])}
            />
          </div>
        )}
        {explained.length > 0 && (
          <div className="space-y-2 pt-2">
            <p className="font-mono text-xs font-medium tracking-[0.04em] text-ink-3 uppercase">What each step did</p>
            <FactList facts={explained.map((s) => [s.label, `${s.detail}${s.seconds === null || s.seconds === undefined ? "" : ` (${seconds(s.seconds)})`}`])} />
          </div>
        )}
        {notes.length > 0 && (
          <div className="space-y-2 pt-2">
            <p className="font-mono text-xs font-medium tracking-[0.04em] text-ink-3 uppercase">Notes from this run</p>
            <ul className="space-y-1">
              {notes.map((n, i) => (
                <li key={i} className="flex gap-1.5 text-ink">
                  <AlertTriangle className="mt-0.5 size-3.5 shrink-0 text-warning" aria-hidden="true" />
                  <span>{n.detail}</span>
                </li>
              ))}
            </ul>
          </div>
        )}
        {Boolean(structure?.notes?.length) && (
          <ul className="list-disc space-y-1 pl-4">
            {(structure?.notes || []).map((n, i) => (
              <li key={i}>{n}</li>
            ))}
          </ul>
        )}
      </Methodology>
    </div>
  );
}
