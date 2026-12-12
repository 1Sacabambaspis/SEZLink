"use client";

import { useMemo, useState, type ReactNode } from "react";
import Link from "next/link";
import { Check, ChevronRight, Download } from "lucide-react";
import { cn } from "@/lib/utils";
import { apiFetch, apiUrl } from "@/lib/api";
import type { DocumentDetail, Locator } from "@/lib/types";
import { Badge, type BadgeTone } from "@/components/signal/Badge";
import { Card } from "@/components/signal/Card";
import { Notice } from "@/components/signal/Layout";
import { Button } from "@/components/ui/button";
import { toast } from "sonner";
import { DocumentSourceViewer } from "./DocumentSourceViewer";
import { PipelineSteps } from "./PipelineSteps";
import { SourceReference } from "./SourceReference";

type Group = "criterion" | "certification" | "capability" | "fact";
const GROUP_ORDER: Group[] = ["criterion", "certification", "capability", "fact"];

/** The business details a file can save to the profile. Any other figure is shown for reference only. */
const CONFIRMABLE = new Set(["capacity_value", "employee_count", "district", "registration_number", "year_established"]);

/** One thing the reader found in the file, with the place it was read from. */
interface Item {
  key: string;
  group: Group;
  title: string;
  meta?: string;
  quote: string;
  page: number;
  locator: Locator | null;
  /** For a business detail: what confirming it saves. */
  fact?: { field: string; value: number | string; unit: string };
}

interface Selection {
  key: string | null;
  locator: Locator | null;
  chunkId: number | null;
  phrase: string | null;
}

/** A place in a file that a link asked to show: a worksheet row or a Word paragraph, on its page. */
export interface SourceMark {
  page: number | null;
  row: number | null;
  para: number | null;
}

const GROUP_TEXT: Record<Group, { title: string; hint: string }> = {
  criterion: { title: "Readiness requirements this file could support", hint: "Confirming one links this file to that requirement in your readiness report." },
  certification: { title: "Certificates", hint: "Confirming one records the certificate as verified, with this file behind it." },
  capability: { title: "Capabilities", hint: "Confirming one records the capability as verified, with this file behind it." },
  fact: { title: "Business details stated in this file", hint: "Confirming one saves that detail to your business profile, with this file and the place it was read from recorded as its source." },
};

function factText(value: number | string, unit: string): string {
  return `${String(value)}${unit && unit !== "%" ? ` ${unit}` : unit === "%" ? "%" : ""}`;
}

function norm(text: string): string {
  return text.replace(/\s+/g, " ").trim().toLowerCase();
}

/** The stored passage an extracted item was read from, so the viewer can mark exactly that spot. */
function chunkFor(doc: DocumentDetail, item: Item) {
  const loc = item.locator;
  if (loc) {
    if (loc.sheet && loc.row != null) {
      const row = doc.passages.find((p) => p.locator?.sheet === loc.sheet && p.locator?.row === loc.row);
      if (row) return row;
    }
    if (loc.paragraph != null) {
      const para = doc.passages.find((p) => p.locator?.paragraph === loc.paragraph);
      if (para) return para;
    }
    if (loc.paragraphs?.length) {
      const paras = doc.passages.find((p) => p.locator?.paragraphs?.some((n) => loc.paragraphs?.includes(n)));
      if (paras) return paras;
    }
    if (loc.bbox) {
      const box = loc.bbox.join(",");
      const boxed = doc.passages.find((p) => p.locator?.bbox && p.locator.bbox.join(",") === box);
      if (boxed) return boxed;
    }
  }
  const quote = norm(item.quote).slice(0, 48);
  const onPage = doc.passages.filter((p) => (p.page ?? 1) === (item.page || 1));
  return (quote ? onPage.find((p) => norm(p.text).includes(quote)) : undefined) ?? onPage[0] ?? doc.passages[0];
}

function matchesMark(loc: Locator | null | undefined, mark: SourceMark): boolean {
  if (!loc) return false;
  if (mark.page && loc.page && loc.page !== mark.page) return false;
  if (mark.row != null) return loc.row === mark.row;
  if (mark.para != null) return loc.paragraph === mark.para || Boolean(loc.paragraphs?.includes(mark.para));
  return false;
}

function toSelection(item: Item, doc: DocumentDetail): Selection {
  const chunk = chunkFor(doc, item);
  return { key: item.key, locator: item.locator ?? chunk?.locator ?? null, chunkId: chunk?.chunk_id ?? null, phrase: item.quote };
}

function initialSelection(doc: DocumentDetail, items: Item[], mark: SourceMark | null): { selection: Selection | null; fromLink: boolean } {
  if (mark && (mark.row != null || mark.para != null)) {
    const item = items.find((i) => matchesMark(i.locator, mark));
    if (item) return { selection: toSelection(item, doc), fromLink: true };
    const chunk = doc.passages.find((p) => matchesMark(p.locator, mark));
    if (chunk) return { selection: { key: null, locator: chunk.locator, chunkId: chunk.chunk_id, phrase: null }, fromLink: true };
    return { selection: null, fromLink: true };
  }
  return { selection: items[0] ? toSelection(items[0], doc) : null, fromLink: false };
}

/**
 * One supporting document: how it was read, the file itself, and everything the reader found in it, each shown
 * where it sits in the file. Nothing found here is verified until the owner ticks it and confirms.
 */
export function EvidenceDocumentPanel({
  doc,
  mark,
  canEdit,
  onConfirmed,
  below,
}: {
  doc: DocumentDetail;
  /** The place a link into this file asked to show. */
  mark?: SourceMark | null;
  canEdit: boolean;
  onConfirmed: () => Promise<void> | void;
  /** Something that belongs under the file itself, in the same column (the search across all documents). */
  below?: ReactNode;
}) {
  const suggestions = doc.suggestions ?? null;
  const items = useMemo<Item[]>(() => {
    const s = doc.suggestions;
    if (!s) return [];
    return [
      ...s.suggested_criteria.map((c) => ({ key: `criterion:${c.criterion_code}`, group: "criterion" as const, title: c.criterion_name, quote: c.quote, page: c.page, locator: c.locator ?? null })),
      ...s.certifications.map((c) => ({
        key: `cert:${c.standard}`,
        group: "certification" as const,
        title: c.certification_name || c.standard,
        meta: c.certificate_no ? `Certificate no. ${c.certificate_no}` : undefined,
        quote: c.quote,
        page: c.page,
        locator: c.locator ?? null,
      })),
      ...s.capabilities.map((c) => ({
        key: `cap:${c.category}`,
        group: "capability" as const,
        title: c.name,
        meta: c.tolerance_mm ? `Tolerance ±${c.tolerance_mm} mm` : undefined,
        quote: c.quote,
        page: c.page,
        locator: c.locator ?? null,
      })),
      // A business detail the profile holds can be saved from this screen; the rest are shown for reference below.
      ...s.profile_facts
        .filter((f) => CONFIRMABLE.has(f.field))
        .map((f) => ({
          key: `fact:${f.field}`,
          group: "fact" as const,
          title: `${f.label}: ${factText(f.value, f.unit)}`,
          quote: f.quote,
          page: f.page,
          locator: f.locator ?? null,
          fact: { field: f.field, value: f.value, unit: f.unit },
        })),
    ];
  }, [doc]);
  const facts = (suggestions?.profile_facts ?? []).filter((f) => CONFIRMABLE.has(f.field));
  const referenceFacts = (suggestions?.profile_facts ?? []).filter((f) => !CONFIRMABLE.has(f.field));

  // `items` changes only when the document changes; the panel is keyed by document, so this runs once per file.
  const start = initialSelection(doc, items, mark ?? null);
  const [checked, setChecked] = useState<Set<string>>(() => new Set(items.map((i) => i.key)));
  const [selection, setSelection] = useState<Selection | null>(start.selection);
  const [fromLink, setFromLink] = useState(start.fromLink);
  const [page, setPage] = useState<number>(mark?.page ?? start.selection?.locator?.page ?? 1);
  const [confirming, setConfirming] = useState(false);
  const [banner, setBanner] = useState<string | null>(null);

  // A link or a search result can ask for a place in this file after it is already open.
  const [seenMark, setSeenMark] = useState(mark ?? null);
  if (mark && mark !== seenMark) {
    setSeenMark(mark);
    const next = initialSelection(doc, items, mark);
    setSelection(next.selection);
    setFromLink(next.fromLink);
    const target = next.selection?.locator?.page ?? mark.page;
    if (target && target !== page) setPage(target);
  }

  const grouped = GROUP_ORDER.map((g) => ({ group: g, ...GROUP_TEXT[g], items: items.filter((i) => i.group === g) })).filter((g) => g.items.length > 0);
  const confirmed = suggestions?.requires_user_confirmation === false;
  const failed = doc.processing_status === "failed";
  const tickedCount = items.filter((i) => checked.has(i.key)).length;

  function openItem(item: Item) {
    setSelection(toSelection(item, doc));
    setFromLink(false);
    if (item.page && item.page !== page) setPage(item.page);
  }

  async function confirm() {
    const s = doc.suggestions;
    if (!s) return;
    setConfirming(true);
    try {
      const payload = {
        criteria: s.suggested_criteria
          .filter((c) => checked.has(`criterion:${c.criterion_code}`))
          .map((c) => ({ criterion_code: c.criterion_code, page_number: c.page, supporting_text: c.quote, locator: c.locator ?? null })),
        // The place each certificate was read from is sent too, so the record keeps it.
        certifications: s.certifications
          .filter((c) => checked.has(`cert:${c.standard}`))
          .map((c) => ({ standard: c.standard, certification_name: c.certification_name, certificate_no: c.certificate_no, page_number: c.page, locator: c.locator ?? null })),
        capabilities: s.capabilities
          .filter((c) => checked.has(`cap:${c.category}`))
          .map((c) => ({ category: c.category, name: c.name, tolerance_mm: c.tolerance_mm, page_number: c.page, locator: c.locator ?? null })),
        // Every business detail the owner ticked, each with the place in the file it was read from.
        facts: facts
          .filter((f) => checked.has(`fact:${f.field}`))
          .map((f) => ({ field: f.field, value: f.value, unit: f.unit, page_number: f.page, locator: f.locator ?? null, supporting_text: f.quote })),
      };
      const res = await apiFetch<{ linked_criteria: string[]; readiness: { scores: { reported: number } } | null }>(`/documents/${doc.id}/confirm-evidence`, {
        method: "POST",
        body: JSON.stringify(payload),
      });
      const count = payload.criteria.length + payload.certifications.length + payload.capabilities.length + payload.facts.length;
      const score = res.readiness?.scores?.reported;
      const summary = `Confirmed ${count} ${count === 1 ? "item" : "items"} from this file.${typeof score === "number" ? ` Your readiness score is now ${score.toFixed(1)} out of 100.` : ""}`;
      setBanner(summary);
      toast.success(summary);
      await onConfirmed();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Could not save what you confirmed");
    } finally {
      setConfirming(false);
    }
  }

  const state: { label: string; tone: BadgeTone } = failed
    ? { label: "Could not be read", tone: "danger" }
    : confirmed
      ? { label: "Confirmed in your profile", tone: "success" }
      : suggestions
        ? { label: "Read by machine · awaits your confirmation", tone: "warning" }
        : { label: "Stored and searchable", tone: "neutral" };

  return (
    <section className="min-w-0 space-y-5" aria-label={`Supporting document: ${doc.document_name}`}>
      <div className="flex flex-wrap items-start justify-between gap-x-6 gap-y-3">
        <div className="min-w-0 flex-1 basis-80">
          <div className="flex flex-wrap items-center gap-2">
            <Badge tone="teal">{suggestions?.detected_type_label || "Supporting document"}</Badge>
            <Badge tone={state.tone}>{state.label}</Badge>
            {doc.is_demo && <Badge tone="neutral">Demonstration file</Badge>}
          </div>
          <h2 className="mt-2 break-words font-display text-xl font-semibold leading-7 tracking-[-0.01em] text-ink">{doc.document_name}</h2>
          <p className="mt-1.5 max-w-3xl text-sm leading-relaxed text-ink-2">
            {failed
              ? "This file is stored, but nothing could be read from it, so it supports nothing yet."
              : suggestions?.summary || "The reader found no certificate, capability or readiness requirement in this file. It is stored, and you can search it below."}
          </p>
        </div>
        <Button variant="secondary" size="sm" asChild className="shrink-0">
          <a href={apiUrl(`/documents/${doc.id}/download`)}>
            <Download className="size-4" aria-hidden="true" />
            Download original
          </a>
        </Button>
      </div>

      <PipelineSteps doc={doc} />

      {banner && (
        <Notice tone="success" role="status" action={<Link href="/readiness" className="rounded-sm font-semibold text-teal-700 underline">See your readiness report</Link>}>
          <p>{banner}</p>
        </Notice>
      )}

      {/* About 60 per cent the file itself, 40 per cent what was read from it; stacked where they would not fit side by side */}
      <div className="grid items-start gap-5 xl:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
        <div className="min-w-0 space-y-2">
          <DocumentSourceViewer
            doc={doc}
            page={page}
            onPageChange={(p) => {
              setPage(p);
              setSelection(null);
              setFromLink(false);
            }}
            locator={selection?.locator ?? null}
            chunkId={selection?.chunkId ?? null}
            phrase={selection?.phrase ?? null}
          />
          {fromLink && !selection && !failed && (
            <Notice tone="info" role="note">
              The link asked for a place in this file that is not stored as a passage. The file is shown without a mark.
            </Notice>
          )}
          {below}
        </div>

        {/* One screen high where it sits beside the file: what was found scrolls inside it, and confirming stays in reach */}
        <Card className="flex flex-col overflow-hidden xl:sticky xl:top-[calc(var(--topbar-h)+1.25rem)] xl:max-h-[calc(100vh-var(--topbar-h)-2.5rem)]">
          <div className="border-b border-line px-4 py-3.5">
            <h3 className="font-display text-base font-semibold text-ink">
              What the reader found{items.length ? <span className="tnum ml-1.5 font-mono text-sm font-medium text-ink-3">({items.length})</span> : null}
            </h3>
            <p className="mt-1 text-[13px] leading-relaxed text-ink-3">
              {items.length ? "Select an item to see where it sits in the file. Nothing here is verified until you tick it and confirm." : "Nothing was recognised as a certificate, capability or readiness requirement."}
            </p>
          </div>

          {items.length > 0 && (
            <div className="scroll-thin max-h-[520px] divide-y divide-line overflow-y-auto xl:max-h-none xl:min-h-0 xl:flex-1">
              {grouped.map((g) => (
                <div key={g.group}>
                  <div className="bg-canvas px-4 py-2.5">
                    <h4 className="text-[13px] font-semibold text-ink">{g.title}</h4>
                    <p className="mt-0.5 text-xs leading-relaxed text-ink-3">{g.hint}</p>
                  </div>
                  <ul className="divide-y divide-line">
                    {g.items.map((item) => {
                      const active = selection?.key === item.key;
                      const ticked = checked.has(item.key);
                      return (
                        <li key={item.key}>
                          <div className={cn("flex items-start gap-3 px-4 py-3 transition-colors duration-150", active ? "bg-teal-50" : "hover:bg-canvas")} data-item={item.key}>
                            <input
                              type="checkbox"
                              checked={ticked}
                              disabled={!canEdit}
                              onChange={() =>
                                setChecked((prev) => {
                                  const next = new Set(prev);
                                  if (next.has(item.key)) next.delete(item.key);
                                  else next.add(item.key);
                                  return next;
                                })
                              }
                              className="mt-1 size-4 shrink-0 rounded-[3px] accent-teal-600"
                              aria-label={`Confirm ${item.title}`}
                            />
                            <div className="min-w-0 flex-1 space-y-1.5">
                              <button
                                type="button"
                                onClick={() => openItem(item)}
                                aria-pressed={active}
                                className="group flex w-full items-start gap-1.5 text-left text-sm font-semibold leading-snug text-ink outline-none focus-visible:ring-2 focus-visible:ring-teal-500/50"
                              >
                                <span className="min-w-0 flex-1 group-hover:text-teal-800">{item.title}</span>
                                <ChevronRight className="mt-0.5 size-3.5 shrink-0 text-ink-4 transition-transform duration-150 group-hover:translate-x-0.5" aria-hidden="true" />
                              </button>
                              {item.meta && <p className="font-mono text-xs text-ink-3">{item.meta}</p>}
                              {item.quote && (
                                <blockquote className={cn("border-l-2 pl-2.5 text-[13px] leading-relaxed text-ink-2 italic", active ? "border-teal-500" : "border-line-2")}>
                                  <span className="line-clamp-3">“{item.quote}”</span>
                                </blockquote>
                              )}
                              <SourceReference source={item.locator} page={item.page} onOpen={() => openItem(item)} />
                            </div>
                          </div>
                        </li>
                      );
                    })}
                  </ul>
                </div>
              ))}
            </div>
          )}

          {referenceFacts.length > 0 && (
            <div className="border-t border-line px-4 py-3">
              <h4 className="text-[13px] font-semibold text-ink">Also found in this file</h4>
              <p className="mb-2.5 text-xs leading-relaxed text-ink-3">Shown for reference. To use one of these as evidence, search for it from the readiness report.</p>
              <ul className="space-y-2">
                {referenceFacts.map((f) => (
                  <li key={f.field} className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[13px] text-ink">
                    <span>
                      {f.label}: <strong className="font-semibold">{factText(f.value, f.unit)}</strong>
                    </span>
                    <SourceReference
                      source={f.locator}
                      page={f.page}
                      onOpen={() => {
                        setSelection({ key: null, locator: f.locator ?? null, chunkId: null, phrase: f.quote });
                        setFromLink(false);
                        if (f.page && f.page !== page) setPage(f.page);
                      }}
                    />
                  </li>
                ))}
              </ul>
            </div>
          )}

          {items.length > 0 && (
            <div className="space-y-3 border-t border-line bg-canvas px-4 py-4">
              <p className="text-[13px] leading-relaxed text-ink-2">
                {canEdit ? (
                  <>
                    Only the {tickedCount === 1 ? "item" : `${tickedCount} items`} you tick are saved to your profile, and only when you confirm. Your name and today&apos;s date are recorded with them.
                  </>
                ) : (
                  "You are signed in as a viewer, so you can inspect this file but cannot confirm anything from it."
                )}
              </p>
              <Button className="w-full" size="lg" disabled={!canEdit || confirming || checked.size === 0} onClick={() => void confirm()}>
                <Check className="size-4" aria-hidden="true" />
                {confirming ? "Saving…" : `Confirm and save to business profile${tickedCount ? ` (${tickedCount})` : ""}`}
              </Button>
            </div>
          )}
        </Card>
      </div>
    </section>
  );
}
