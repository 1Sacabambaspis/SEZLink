"use client";

import { useState } from "react";
import Link from "next/link";
import { FileSearch, RefreshCw, Send } from "lucide-react";
import { cn } from "@/lib/utils";
import { apiFetch, ApiError, useApi } from "@/lib/api";
import { useSession } from "@/lib/session";
import type { DocumentDetail, Locator, MatchDetail, RequirementRow, SearchSignal, SourceRef, SystemCapabilities } from "@/lib/types";
import { Badge, type BadgeTone } from "@/components/signal/Badge";
import { Card } from "@/components/signal/Card";
import { LoadError, Notice, PageSkeleton } from "@/components/signal/Layout";
import { Segmented, TabPanel } from "@/components/signal/Segmented";
import { StatusMark } from "@/components/signal/StatusMark";
import { Button } from "@/components/ui/button";
import { toast } from "sonner";
import { DocumentSourceViewer } from "./DocumentSourceViewer";
import { DocumentTray, type TrayItem } from "./DocumentTray";
import { EvidenceSearchPanel, type DecisionOutcome } from "./EvidenceSearchPanel";
import { FactList, Methodology } from "./Methodology";
import { PipelineSteps } from "./PipelineSteps";
import { SourceReference } from "./SourceReference";
import { UploadButton } from "./UploadButton";

interface DocListResponse {
  items: TrayItem[];
  total: number;
}

interface AskResponse {
  answer: string | null;
  citations: Array<{
    chunk_id?: number;
    page: number | null;
    text: string;
    section: string | null;
    locator?: Locator | null;
    source?: string;
    signal: SearchSignal;
    explanation: string;
  }>;
  method: string;
  note: string | null;
}

interface EvidenceResponse {
  records: Array<{
    id: number;
    document_id: number;
    document_name: string;
    page: number | null;
    locator: Locator | null;
    status: string;
    origin: string | null;
    origin_label?: string | null;
    verified_by: string | null;
    verification_date: string | null;
    text: string | null;
    note: string | null;
  }>;
  met_with_evidence?: boolean;
  human_review?: { decision: string; note: string | null; reviewed_by: string | null } | null;
}

export interface TenderLink {
  docId: number;
  page: number | null;
  locator: Locator | null;
  chunkId: number | null;
}

/** Where the viewer is asked to look: a requirement's clause, or a place a link or a search result pointed at. */
type Focus = { kind: "requirement"; id: number } | { kind: "place"; page: number | null; locator: Locator | null; chunkId: number | null };

const SIGNAL: Record<SearchSignal, { label: string; tone: BadgeTone }> = {
  both: { label: "Wording + meaning", tone: "teal" },
  lexical: { label: "Wording only", tone: "neutral" },
  semantic: { label: "Meaning only", tone: "neutral" },
  none: { label: "Weak match", tone: "warning" },
};

function howFound(req: RequirementRow): string {
  if (req.extraction_method === "llm") {
    return "Read by a language model from the tender's text. What a model reads is not verified until a person checks it against the page.";
  }
  if (req.extraction_method === "rules") {
    return "Found by a wording rule: the tender's text was searched for the clause that states this requirement. No confidence number exists for a rule match.";
  }
  return `Found by ${req.extraction_method || "the reader"}.`;
}

function norm(text: string): string {
  return text.replace(/\s+/g, " ").trim().toLowerCase();
}

/** The stored passage a requirement's clause was read from, so the viewer can mark it when no finer locator exists. */
function clauseChunk(doc: DocumentDetail, req: RequirementRow) {
  const wanted = req.source_locator?.bbox;
  if (wanted) {
    const boxed = doc.passages.find((p) => p.locator?.bbox && p.locator.bbox.join(",") === wanted.join(","));
    if (boxed) return boxed;
  }
  const quote = norm(req.supporting_text || "").slice(0, 60);
  const onPage = doc.passages.filter((p) => (p.page ?? 1) === (req.source_page || 1));
  return (quote ? onPage.find((p) => norm(p.text).includes(quote)) : undefined) ?? onPage[0];
}

function evidenceRefs(value: MatchDetail["requirements"][number]["evidence"]): SourceRef[] {
  if (Array.isArray(value)) {
    return value
      .filter((e): e is SourceRef => Boolean(e) && typeof e === "object" && "document_id" in e)
      .map((e) => ({ ...(e as unknown as SourceRef), document_type: "evidence" as const }));
  }
  return [];
}

/**
 * The tender workspace: the buyer's document beside the requirements read from it, each requirement beside its own
 * clause, and the evidence on file for it. A requirement without a machine rule is decided here by a person.
 */
export function TenderWorkspace({
  docId,
  link,
  onSelectDoc,
  onOpenSource,
  onPageShown,
}: {
  docId: number | null;
  /** A place in a tender that a link asked to show, for one named tender. */
  link: TenderLink | null;
  onSelectDoc: (id: number) => void | Promise<void>;
  onOpenSource: (source: SourceRef) => void;
  onPageShown: (page: number) => void;
}) {
  const { canEdit } = useSession();
  const { data: listData, error: listError, reload: reloadList } = useApi<DocListResponse>("/documents?document_type=procurement");
  const { data: caps } = useApi<SystemCapabilities>("/system/capabilities");
  const fallback = listData?.items.find((d) => d.opportunity_code === "OPP-0042") ?? listData?.items[0];
  const activeId = docId ?? fallback?.id ?? null;
  const { data: doc, loading, error: docError, reload } = useApi<DocumentDetail>(activeId ? `/documents/${activeId}` : null);
  // A link names one tender; it does not follow the viewer to another one.
  const linked = link && link.docId === activeId ? link : { page: null, locator: null, chunkId: null };
  const [uploading, setUploading] = useState(false);
  const [reprocessBusy, setReprocessBusy] = useState(false);
  const accepts = caps?.document_intelligence.accepts?.length ? caps.document_intelligence.accepts.join(",") : ".pdf,.docx,.xlsx";
  const sizeLabel = caps?.limits?.max_upload_label;

  async function uploadTender(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    setUploading(true);
    try {
      const fd = new FormData();
      fd.append("file", file);
      fd.append("district", "johor_bahru");
      const res = await apiFetch<{ document: { id: number } }>("/opportunities/analyze", { method: "POST", body: fd });
      toast.success(`Read ${file.name}. Check each requirement against its clause before relying on it.`);
      await reloadList();
      await onSelectDoc(res.document.id);
    } catch (err) {
      const message = err instanceof ApiError ? err.message : "The tender could not be read.";
      toast.error(message);
      // A file that could not be read is still stored, so that its owner sees it listed with the reason.
      const failedId = err instanceof ApiError ? (err.detail?.document_id as number | undefined) : undefined;
      await reloadList();
      if (failedId) await onSelectDoc(failedId);
    } finally {
      setUploading(false);
    }
  }

  async function reprocess() {
    if (!doc) return;
    setReprocessBusy(true);
    try {
      await apiFetch(`/documents/${doc.id}/process`, { method: "POST" });
      toast.success("The tender was read again.");
      await reload();
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Reading the tender again failed");
    } finally {
      setReprocessBusy(false);
    }
  }

  const files = listData?.items.length ?? 0;

  return (
    <div className="space-y-5">
      <Card className="space-y-3 p-4">
        <div className="flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
          <div className="min-w-0 flex-1">
            <p className="mb-2.5 text-[13px] font-medium text-ink-3">
              Buyer tender documents · <span className="tnum font-mono text-ink-2">{files}</span>
            </p>
            <DocumentTray label="Buyer tender documents" items={listData?.items ?? []} activeId={activeId} onSelect={(id) => void onSelectDoc(id)} selectId="tender-document" empty="No buyer tenders on record yet." />
          </div>
          <div className="flex shrink-0 flex-wrap items-center gap-2.5">
            {canEdit && (
              <UploadButton label="Upload a tender or contract" busyLabel="Reading the tender…" busy={uploading} accepts={accepts} inputLabel="Upload a buyer tender" onChange={(e) => void uploadTender(e)} />
            )}
            {doc && canEdit && (
              <Button variant="secondary" size="lg" onClick={() => void reprocess()} disabled={reprocessBusy}>
                <RefreshCw className={cn("size-4", reprocessBusy && "animate-spin")} aria-hidden="true" /> Read again
              </Button>
            )}
          </div>
        </div>
        {uploading && (
          <div className="progress-line m-fade" role="status" aria-label="Reading the tender">
            <span className="sr-only">Reading the tender…</span>
          </div>
        )}
        {reprocessBusy && (
          <div className="progress-line m-fade" role="status" aria-label="Reading the tender again">
            <span className="sr-only">Reading the tender again…</span>
          </div>
        )}
      </Card>
      {listError && <LoadError error={listError} title="The tender documents could not be listed" onRetry={() => void reloadList()} />}

      <p className="text-[13px] leading-relaxed text-ink-3">
        Tender uploads: PDF, Word or Excel{sizeLabel ? `, up to ${sizeLabel}` : ""}. Requirements are read from the file; a quotation is never treated as proof that your business meets one.
      </p>

      {loading || !doc ? (
        docError ? (
          <LoadError error={docError} title="The tender could not be opened" onRetry={() => void reload()} />
        ) : activeId ? (
          <PageSkeleton figures={3} />
        ) : (
          <Card className="flex flex-col items-center px-6 py-14 text-center">
            <p className="font-display text-lg font-semibold text-ink">No buyer tender is open</p>
            <p className="mt-1 max-w-md text-sm leading-relaxed text-ink-3">Upload a buyer&apos;s tender or contract, and every requirement read from it appears beside the clause it came from.</p>
          </Card>
        )
      ) : (
        // Keyed by document so each tender starts on its own first requirement.
        <TenderDocument key={doc.id} doc={doc} linked={linked} canEdit={canEdit} onReload={reload} onOpenSource={onOpenSource} onPageShown={onPageShown} />
      )}
    </div>
  );
}

function TenderDocument({
  doc,
  linked,
  canEdit,
  onReload,
  onOpenSource,
  onPageShown,
}: {
  doc: DocumentDetail;
  linked: { page: number | null; locator: Locator | null; chunkId: number | null };
  canEdit: boolean;
  onReload: () => Promise<void>;
  onOpenSource: (source: SourceRef) => void;
  onPageShown: (page: number) => void;
}) {
  const first = doc.requirements[0];
  const hasLink = Boolean(linked.locator || linked.chunkId || linked.page);
  const [focus, setFocus] = useState<Focus | null>(() =>
    hasLink ? { kind: "place", page: linked.page, locator: linked.locator, chunkId: linked.chunkId } : first ? { kind: "requirement", id: first.id } : null,
  );
  const [page, setPage] = useState<number>(() => linked.page ?? first?.source_page ?? 1);
  const [rightTab, setRightTab] = useState<"inspector" | "ask">("inspector");
  const [question, setQuestion] = useState("");
  const [askResult, setAskResult] = useState<AskResponse | null>(null);
  const [asking, setAsking] = useState(false);

  const selectedReq = focus?.kind === "requirement" ? (doc.requirements.find((r) => r.id === focus.id) ?? null) : null;
  const matched = selectedReq ? (doc.match?.requirements.find((r) => r.id === selectedReq.id) ?? null) : null;
  const needsPerson = Boolean(selectedReq && !selectedReq.check);
  const evidencePath = needsPerson && selectedReq ? `/evidence/requirements/${selectedReq.id}` : null;
  const { data: evidence, reload: reloadEvidence } = useApi<EvidenceResponse>(evidencePath);

  const chunk = selectedReq && selectedReq.source_page === page ? clauseChunk(doc, selectedReq) : undefined;
  const viewerLocator = focus?.kind === "place" ? focus.locator : selectedReq?.source_locator ?? chunk?.locator ?? null;
  const viewerChunk = focus?.kind === "place" ? focus.chunkId : chunk?.chunk_id ?? null;
  const viewerPhrase = focus?.kind === "place" ? null : selectedReq?.supporting_text ?? null;

  function showPage(next: number) {
    setPage(next);
    onPageShown(next);
  }

  function openRequirement(req: RequirementRow) {
    setFocus({ kind: "requirement", id: req.id });
    if (req.source_page) showPage(req.source_page);
    setRightTab("inspector");
  }

  async function submitQuestion(e: React.FormEvent) {
    e.preventDefault();
    if (question.trim().length < 3) return;
    setAsking(true);
    try {
      setAskResult(await apiFetch<AskResponse>(`/documents/${doc.id}/ask`, { method: "POST", body: JSON.stringify({ question: question.trim() }) }));
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "The question could not be answered");
    } finally {
      setAsking(false);
    }
  }

  function afterDecision(outcome: DecisionOutcome) {
    void onReload();
    void reloadEvidence();
    if (typeof outcome.readiness === "number") toast.message(`Readiness score is now ${outcome.readiness.toFixed(1)} / 100`);
  }

  const refs = matched ? evidenceRefs(matched.evidence) : [];
  const LEVEL_TONE: Record<string, BadgeTone> = { mandatory: "dark", preferred: "outline", optional: "outline" };

  return (
    <div className="space-y-5">
      {doc.opportunity && (
        <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
          <h2 className="font-display text-xl font-semibold leading-7 tracking-[-0.01em] text-ink">
            <span className="font-mono text-base font-medium text-ink-3">{doc.opportunity.code}</span> · {doc.opportunity.title}
          </h2>
          <Badge tone="neutral">{doc.opportunity.district_name}</Badge>
          <Badge tone={doc.is_demo ? "neutral" : "teal"}>{doc.is_demo ? "Demonstration tender" : "Uploaded tender"}</Badge>
        </div>
      )}

      <PipelineSteps doc={doc} />

      {/* About 60 per cent the tender itself, 40 per cent what was read from it; stacked where they would not fit side by side */}
      <div className="grid items-start gap-5 xl:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
        <div className="min-w-0">
          <DocumentSourceViewer doc={doc} page={page} onPageChange={showPage} locator={viewerLocator} chunkId={viewerChunk} phrase={viewerPhrase} />
        </div>

        <div className="min-w-0 space-y-5">
          <Card className="overflow-hidden">
            <div className="flex flex-wrap items-center justify-between gap-2 px-4 py-3">
              <h3 className="font-display text-base font-semibold text-ink">Requirements in this tender</h3>
              <Badge tone={doc.extraction_method === "llm" ? "teal" : "neutral"}>{doc.extraction_method === "llm" ? "Read by a model" : "Found by wording rules"}</Badge>
            </div>
            {!doc.requirements.length ? (
              <p className="border-t border-line px-4 py-5 text-sm text-ink-3">No requirements were read from this document.</p>
            ) : (
              <ul className="scroll-thin max-h-[300px] divide-y divide-line overflow-y-auto border-t border-line" aria-label="Requirements">
                {doc.requirements.map((req) => {
                  const active = selectedReq?.id === req.id;
                  const m = doc.match?.requirements.find((x) => x.id === req.id);
                  return (
                    <li key={req.id}>
                      <button
                        type="button"
                        onClick={() => openRequirement(req)}
                        aria-current={active ? "true" : undefined}
                        className={cn(
                          "flex w-full items-start gap-3 px-4 py-3 text-left outline-none transition-colors duration-150 focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-teal-500/50",
                          active ? "bg-teal-50 ring-1 ring-teal-300 ring-inset" : "hover:bg-canvas",
                        )}
                      >
                        <div className="min-w-0 flex-1">
                          <div className="flex flex-wrap items-center gap-2">
                            <Badge mono tone={LEVEL_TONE[req.level] ?? "outline"}>
                              {req.level}
                            </Badge>
                            <span className="truncate text-xs capitalize text-ink-3">{req.category.replace(/_/g, " ")}</span>
                            <span className="ml-auto shrink-0 font-mono text-xs text-ink-3">{req.source_page ? `Page ${req.source_page}` : "No page"}</span>
                          </div>
                          <p className="mt-1.5 text-sm leading-snug font-semibold text-ink">{req.name}</p>
                          <div className="mt-1.5 flex flex-wrap items-center gap-2">
                            {/* A requirement with no rule always comes out "needs review": said once, not twice. */}
                            {m && m.outcome !== "manual_review" ? <StatusMark status={m.outcome} label={m.outcome_label} size="xs" /> : null}
                            {!m && <span className="text-xs text-ink-3">Not compared</span>}
                            {req.check ? <span className="text-xs text-ink-3">Checked on your records</span> : <Badge tone={canEdit ? "warning" : "neutral"}>Needs your review</Badge>}
                          </div>
                        </div>
                      </button>
                    </li>
                  );
                })}
              </ul>
            )}
          </Card>

          <Card className="flex min-w-0 flex-col overflow-hidden">
            <div className="border-b border-line px-3 py-2.5">
              <Segmented
                label="Requirement detail"
                value={rightTab}
                onChange={setRightTab}
                panelId="tender-detail-panel"
                className="w-full [&>button]:flex-1"
                options={[
                  { value: "inspector", label: "Clause & evidence" },
                  { value: "ask", label: "Ask this document" },
                ]}
              />
            </div>
            <TabPanel id="tender-detail-panel" className="scroll-thin max-h-[620px] overflow-y-auto">
              {rightTab === "inspector" ? (
                selectedReq ? (
                  <div className="space-y-5 p-4">
                    <div className="space-y-2">
                      <div className="flex flex-wrap items-center gap-2">
                        <Badge mono tone={LEVEL_TONE[selectedReq.level] ?? "outline"}>
                          {selectedReq.level}
                        </Badge>
                        <Badge tone={selectedReq.quote_verified ? "success" : "warning"}>{selectedReq.quote_verified ? "Quoted wording found in the text" : "Quoted wording not found: check the page"}</Badge>
                      </div>
                      <h4 className="font-display text-lg font-semibold leading-6 text-ink">{selectedReq.name}</h4>
                      {selectedReq.description && selectedReq.description !== selectedReq.name && <p className="text-sm leading-relaxed text-ink-2">{selectedReq.description}</p>}
                    </div>

                    <div className="space-y-2">
                      <p className="text-[13px] font-semibold text-ink">The clause, where it is written</p>
                      <blockquote className="rounded-md border border-teal-200 bg-teal-50 px-3.5 py-3 text-sm leading-relaxed text-ink italic">
                        {selectedReq.supporting_text ? `“${selectedReq.supporting_text}”` : "No wording was stored for this requirement. Read the page itself."}
                      </blockquote>
                      {selectedReq.source_page ? (
                        <button
                          type="button"
                          onClick={() => openRequirement(selectedReq)}
                          className="inline-flex items-center gap-1.5 rounded-sm text-[13px] font-medium text-teal-700 hover:underline focus-visible:ring-2 focus-visible:ring-teal-500/50"
                        >
                          <FileSearch className="size-3.5" aria-hidden="true" />
                          Show page {selectedReq.source_page} in the viewer
                        </button>
                      ) : null}
                    </div>

                    <Methodology title="How this requirement was found" summary={howFound(selectedReq)}>
                      <FactList
                        facts={[
                          ["Found by", selectedReq.extraction_method === "llm" ? "A language model" : "A wording rule"],
                          [
                            "Confidence",
                            typeof selectedReq.confidence === "number" && selectedReq.confidence_source
                              ? `${selectedReq.confidence.toFixed(2)}${selectedReq.confidence_label ? ` — ${selectedReq.confidence_label}` : ""}`
                              : selectedReq.confidence_label || "No confidence number",
                          ],
                          [
                            "Word recognition",
                            typeof selectedReq.ocr_confidence === "number"
                              ? `${selectedReq.ocr_confidence.toFixed(2)}${selectedReq.ocr_confidence_basis ? ` — ${selectedReq.ocr_confidence_basis}` : ""}. This is how clearly the reading service read the words, not whether they are true.`
                              : "Not measured for this document.",
                          ],
                          [
                            "Quoted wording",
                            selectedReq.quote_verified
                              ? "The quoted sentence was found again in the document's own text."
                              : "The quoted sentence could not be found again in the document's own text. Check it against the page.",
                          ],
                        ]}
                      />
                    </Methodology>

                    {matched && (
                      <div className="space-y-2.5 border-t border-line pt-4">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <p className="text-[13px] font-semibold text-ink">How your business compares</p>
                          <StatusMark status={matched.outcome} label={matched.outcome_label} size="xs" />
                        </div>
                        <p className="text-sm leading-relaxed text-ink-2">{matched.reason}</p>
                        {typeof matched.evidence === "string" && matched.evidence && <p className="font-mono text-xs font-medium text-success">{matched.evidence}</p>}
                        {refs.length > 0 && (
                          <ul className="space-y-1.5">
                            {refs.map((ref, i) => (
                              <li key={`${ref.document_id}-${i}`}>
                                <SourceReference source={ref} showDocument onOpen={() => onOpenSource(ref)} />
                              </li>
                            ))}
                          </ul>
                        )}
                      </div>
                    )}

                    {needsPerson && (
                      <div className="space-y-2.5 border-t border-line pt-4">
                        <p className="text-[13px] font-semibold text-ink">What is on file for this requirement</p>
                        {evidence?.human_review && (
                          <Notice tone={evidence.human_review.decision === "supports" ? "success" : "danger"} role="note">
                            {evidence.human_review.decision === "supports" ? "You confirmed that your business meets this" : "You recorded that your business does not meet this"}
                            {evidence.human_review.reviewed_by ? ` (${evidence.human_review.reviewed_by})` : ""}.
                            {evidence.human_review.note ? ` Note: ${evidence.human_review.note}` : ""}
                          </Notice>
                        )}
                        {evidence?.records.length ? (
                          <ul className="space-y-2">
                            {evidence.records.map((r) => {
                              const ref: SourceRef = {
                                document_id: r.document_id,
                                document_name: r.document_name,
                                page: r.page,
                                sheet: r.locator?.sheet ?? null,
                                row: r.locator?.row ?? null,
                                cells: r.locator?.cells ?? null,
                                table: r.locator?.table ?? null,
                                locator: r.locator,
                                document_type: "evidence",
                              };
                              return (
                                <li key={r.id} className="rounded-md border border-line bg-canvas p-3">
                                  <div className="flex flex-wrap items-center gap-2">
                                    <SourceReference source={ref} showDocument onOpen={() => onOpenSource(ref)} />
                                    {r.origin_label && <Badge tone={r.status === "verified" ? "success" : "neutral"}>{r.origin_label}</Badge>}
                                  </div>
                                  {r.verified_by && (
                                    <p className="mt-1 text-xs text-ink-3">
                                      Confirmed by {r.verified_by}
                                      {r.verification_date ? ` on ${r.verification_date}` : ""}
                                    </p>
                                  )}
                                  {r.note && <p className="mt-1 text-[13px] text-ink-2">{r.note}</p>}
                                </li>
                              );
                            })}
                          </ul>
                        ) : (
                          !evidence?.human_review && <p className="text-sm text-ink-3">No document has been linked to this requirement yet.</p>
                        )}
                      </div>
                    )}

                    {needsPerson && selectedReq && (
                      <EvidenceSearchPanel
                        embedded
                        target={{ kind: "requirement", id: selectedReq.id, name: selectedReq.name, description: selectedReq.description, hasRule: false }}
                        initialQuery={selectedReq.name}
                        readOnly={!canEdit}
                        onDecision={afterDecision}
                        onOpenSource={onOpenSource}
                      />
                    )}

                    {!needsPerson && (
                      <Notice tone="info" role="note">
                        This requirement is checked against your business records automatically. To change the result, confirm the underlying record in your{" "}
                        <Link href="/readiness" className="rounded-sm font-semibold text-teal-700 underline">
                          readiness report
                        </Link>
                        .
                      </Notice>
                    )}
                  </div>
                ) : (
                  <p className="p-5 text-sm text-ink-3">Select a requirement to see its clause and the evidence for it.</p>
                )
              ) : (
                <div className="space-y-4 p-4">
                  <p className="text-sm leading-relaxed text-ink-2">Ask about this tender. The passages it finds are shown with the reason each one was found; no answer is written for you unless a language model is connected.</p>
                  <form onSubmit={(e) => void submitQuestion(e)} className="flex gap-2">
                    <input
                      value={question}
                      onChange={(e) => setQuestion(e.target.value)}
                      placeholder="e.g. What volume is required?"
                      aria-label="Ask this document"
                      className="input min-w-0 flex-1"
                    />
                    <Button type="submit" size="lg" disabled={asking || question.trim().length < 3} aria-label="Search the document">
                      <Send className={cn("size-4", asking && "animate-pulse")} aria-hidden="true" />
                    </Button>
                  </form>
                  {askResult && (
                    <div className="space-y-3 border-t border-line pt-4">
                      {askResult.note && <Notice tone="info" role="note">{askResult.note}</Notice>}
                      {askResult.answer && (
                        <div className="m-fade rounded-md border border-teal-200 bg-teal-50 px-3.5 py-3 text-sm leading-relaxed text-ink">{askResult.answer}</div>
                      )}
                      {askResult.citations.length === 0 && !askResult.answer && <p className="text-sm text-ink-3">No passage in this document matched the question.</p>}
                      <ul className="space-y-2">
                        {askResult.citations.map((c, idx) => (
                          <li key={c.chunk_id ?? idx} className="rounded-md border border-line bg-canvas p-3">
                            <div className="flex flex-wrap items-start justify-between gap-2">
                              <p className="min-w-0 flex-1 text-sm leading-snug font-medium text-ink basis-60">{c.explanation}</p>
                              <Badge tone={SIGNAL[c.signal].tone}>{SIGNAL[c.signal].label}</Badge>
                            </div>
                            <p className="mt-1.5 text-[13px] leading-relaxed text-ink-2">{c.text}</p>
                            <button
                              type="button"
                              onClick={() => {
                                if (c.page) showPage(c.page);
                                setFocus({ kind: "place", page: c.page, locator: c.locator ?? null, chunkId: c.chunk_id ?? null });
                              }}
                              className="mt-2 inline-flex items-center gap-1.5 rounded-sm text-[13px] font-medium text-teal-700 hover:underline"
                            >
                              <FileSearch className="size-3.5" aria-hidden="true" />
                              Show {c.source || (c.page ? `page ${c.page}` : "the passage")}
                            </button>
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}
                </div>
              )}
            </TabPanel>
          </Card>
        </div>
      </div>
    </div>
  );
}
