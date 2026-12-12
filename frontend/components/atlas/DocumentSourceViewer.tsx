"use client";

import { useEffect, useState } from "react";
import { ChevronLeft, ChevronRight, Download } from "lucide-react";
import { cn } from "@/lib/utils";
import { apiFetch, apiUrl, paragraphNumbers } from "@/lib/api";
import type { DocumentDetail, Locator, WorksheetView } from "@/lib/types";
import { Skeleton } from "@/components/signal/Layout";

interface LocateResponse {
  rects: Array<[number, number, number, number]>;
  /** Width and height of the page in PDF points. */
  page_size: [number, number];
  /** The reading service's own page size for a photo, in its own units. */
  azure_size?: [number, number, string] | null;
}

const QUOTE_FILL = "rgba(45, 130, 120, 0.24)";
const QUOTE_STROKE = "#24706a";
const BOX_STROKE = "#b07614";

function passageLabel(locator: Locator | null | undefined): string {
  if (!locator) return "";
  const numbers = paragraphNumbers(locator);
  if (numbers.length) return numbers.length === 1 ? `¶ ${numbers[0]}` : `¶ ${numbers[0]}–${numbers[numbers.length - 1]}`;
  if (locator.table != null && locator.row != null) return `Table ${locator.table + 1}, row ${locator.row + 1}`;
  return "";
}

function samePlace(a: Locator | null | undefined, b: Locator | null | undefined): boolean {
  if (!a || !b) return false;
  if (a.paragraph != null || b.paragraph != null || a.paragraphs || b.paragraphs) {
    const pa = a.paragraphs ?? (a.paragraph != null ? [a.paragraph] : []);
    const pb = b.paragraphs ?? (b.paragraph != null ? [b.paragraph] : []);
    return pa.some((n) => pb.includes(n));
  }
  if (a.table != null || b.table != null) return a.table === b.table && a.row === b.row;
  return false;
}

const ARROW =
  "inline-flex size-8 shrink-0 items-center justify-center rounded-md text-ink-2 transition-colors duration-150 hover:bg-surface-2 hover:text-ink focus-visible:ring-2 focus-visible:ring-teal-500/50 disabled:opacity-35 disabled:hover:bg-transparent";

/** The viewer's own toolbar: which file, which page or worksheet, and the way back to the original. */
function Nav({
  doc,
  page,
  pageCount,
  onPageChange,
  sheetName,
  trailing,
}: {
  doc: DocumentDetail;
  page: number;
  pageCount: number;
  onPageChange: (page: number) => void;
  sheetName?: string | null;
  trailing?: React.ReactNode;
}) {
  const kind = doc.source_kind;
  const unit = kind === "xlsx" ? "worksheet" : "page";
  return (
    <div className="flex min-h-12 items-center justify-between gap-3 border-b border-line bg-surface px-3 py-2">
      <div className="flex min-w-0 items-center gap-2">
        <span className="min-w-0 truncate text-sm font-medium text-ink" title={doc.document_name}>
          {doc.document_name}
        </span>
        <span className="hidden shrink-0 rounded-xs bg-surface-2 px-1.5 py-0.5 font-mono text-xs text-ink-3 sm:inline">{kind === "xlsx" ? "Worksheet" : "Source file"}</span>
      </div>
      <div className="flex shrink-0 items-center gap-1">
        {trailing}
        {kind !== "docx" && pageCount > 1 && (
          <>
            <button type="button" disabled={page <= 1} onClick={() => onPageChange(Math.max(1, page - 1))} className={ARROW} aria-label={`Previous ${unit}`}>
              <ChevronLeft className="size-4" aria-hidden="true" />
            </button>
            <span className="tnum min-w-14 text-center font-mono text-xs text-ink-2">{kind === "xlsx" ? sheetName || `Worksheet ${page}` : `${page} / ${pageCount}`}</span>
            <button type="button" disabled={page >= pageCount} onClick={() => onPageChange(Math.min(pageCount, page + 1))} className={ARROW} aria-label={`Next ${unit}`}>
              <ChevronRight className="size-4" aria-hidden="true" />
            </button>
          </>
        )}
        <a
          href={apiUrl(`/documents/${doc.id}/download`)}
          className={ARROW}
          title="Download the original file"
          aria-label="Download the original file"
        >
          <Download className="size-4" aria-hidden="true" />
        </a>
      </div>
    </div>
  );
}

/** A column of page thumbnails, so a long file can be leafed through instead of stepped through one page at a time. */
function PageRail({ doc, page, pageCount, onPageChange }: { doc: DocumentDetail; page: number; pageCount: number; onPageChange: (page: number) => void }) {
  return (
    <div aria-label="Pages" className="scroll-thin hidden w-[76px] shrink-0 flex-col gap-2 overflow-y-auto border-r border-line bg-canvas p-2 md:flex">
      {Array.from({ length: pageCount }, (_, i) => i + 1).map((n) => (
        <button
          key={n}
          type="button"
          onClick={() => onPageChange(n)}
          aria-current={n === page ? "true" : undefined}
          aria-label={`Page ${n}`}
          className={cn(
            "group flex flex-col items-center gap-1 rounded-sm p-1 outline-none transition-[background-color,box-shadow] duration-150 focus-visible:ring-2 focus-visible:ring-teal-500/50",
            n === page ? "bg-teal-50 shadow-[inset_0_0_0_2px_var(--color-teal-500)]" : "hover:bg-surface",
          )}
        >
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img
            src={apiUrl(`/documents/${doc.id}/pages/${n}?dpi=72`)}
            alt=""
            loading="lazy"
            className="aspect-[210/297] w-full rounded-[2px] bg-white object-cover object-top shadow-[0_0_0_1px_var(--color-line)]"
          />
          <span className={cn("tnum font-mono text-xs", n === page ? "font-semibold text-teal-800" : "text-ink-3")}>{n}</span>
        </button>
      ))}
    </div>
  );
}

/** A PDF page as an image, with the quoted wording marked from the file's own text layer and the passage box drawn over it. */
function PdfPage({ doc, page, mark, phrase }: { doc: DocumentDetail; page: number; mark: Locator | null; phrase: string | null }) {
  const [located, setLocated] = useState<LocateResponse | null>(null);
  const [loaded, setLoaded] = useState(false);
  const wanted = phrase && phrase.length >= 4 ? phrase.slice(0, 140) : "";

  useEffect(() => {
    let cancelled = false;
    apiFetch<LocateResponse>(`/documents/${doc.id}/locate?page=${page}&phrase=${encodeURIComponent(wanted)}`)
      .then(
        (res) => {
          if (!cancelled) setLocated(res);
        },
        () => {
          if (!cancelled) setLocated(null);
        },
      );
    return () => {
      cancelled = true;
    };
  }, [doc.id, page, wanted]);

  const hasBox = Boolean(mark?.bbox) || Boolean(mark?.polygons?.length);
  const hasWording = Boolean(located?.rects.length);
  const serviceSize = mark?.azure_size ?? null;
  // A box from the file is in PDF points; a box from a reading service is in the units that service reports.
  const box =
    serviceSize && mark?.polygons?.length && !mark.bbox ? { w: serviceSize[0], h: serviceSize[1] } : { w: located?.page_size[0] ?? 0, h: located?.page_size[1] ?? 0 };
  const overlay = (hasBox || hasWording) && box.w > 0;

  return (
    <div className="bg-surface-2 p-3 sm:p-5">
      <div className="relative mx-auto w-full max-w-[820px] bg-white shadow-[0_1px_3px_rgba(16,29,45,0.14),0_8px_24px_-12px_rgba(16,29,45,0.28)]">
        {!loaded && <Skeleton className="absolute inset-0 aspect-[210/297] w-full rounded-none" />}
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img
          src={apiUrl(`/documents/${doc.id}/pages/${page}?dpi=130`)}
          alt={`${doc.document_name}, page ${page}`}
          onLoad={() => setLoaded(true)}
          className={cn("block h-auto w-full transition-opacity duration-300", loaded ? "opacity-100" : "opacity-0")}
        />
        {overlay && loaded && (
          <svg key={`${page}:${wanted}`} viewBox={`0 0 ${box.w} ${box.h}`} className="m-fade pointer-events-none absolute inset-0 h-full w-full" aria-hidden="true">
            {mark?.polygons?.map((poly, idx) => (
              <polygon
                key={`p${idx}`}
                points={poly.map((n, i, all) => (i % 2 === 0 ? `${n},${all[i + 1]}` : "")).filter(Boolean).join(" ")}
                fill="rgba(176, 118, 20, 0.12)"
                stroke={BOX_STROKE}
                strokeWidth="1.4"
              />
            ))}
            {mark?.bbox && (
              <rect
                x={mark.bbox[0] - 3}
                y={mark.bbox[1] - 2}
                width={mark.bbox[2] - mark.bbox[0] + 6}
                height={mark.bbox[3] - mark.bbox[1] + 4}
                fill="none"
                stroke={BOX_STROKE}
                strokeWidth="1.6"
                strokeDasharray="5 3"
              />
            )}
            {located?.rects.map(([x0, y0, x1, y1], idx) => (
              <rect key={`w${idx}`} x={x0 - 2} y={y0 - 1} width={x1 - x0 + 4} height={y1 - y0 + 2} fill={QUOTE_FILL} stroke={QUOTE_STROKE} strokeWidth="1.2" />
            ))}
          </svg>
        )}
      </div>
      <div className="mx-auto mt-3 flex min-h-5 max-w-[820px] flex-wrap gap-x-5 gap-y-1 text-xs text-ink-3">
        <span className="inline-flex items-center gap-1.5">
          <span aria-hidden="true" className="h-2.5 w-2.5 rounded-[2px] border border-teal-600 bg-teal-500/25" /> Quoted wording
        </span>
        {hasBox && (
          <span className="inline-flex items-center gap-1.5">
            <span aria-hidden="true" className="h-0 w-4 border-t-2 border-dashed border-warning-bar" /> Passage as stored
          </span>
        )}
      </div>
    </div>
  );
}

/** A photo or scan: the image is its own page. Boxes come from the reading service, in the units it reports. */
function ImagePage({ doc, mark }: { doc: DocumentDetail; mark: Locator | null }) {
  const size = mark?.azure_size ?? null;
  return (
    <div className="bg-surface-2 p-3 sm:p-5">
      <div className="relative mx-auto w-full max-w-[820px] bg-white shadow-[0_1px_3px_rgba(16,29,45,0.14),0_8px_24px_-12px_rgba(16,29,45,0.28)]">
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img src={apiUrl(`/documents/${doc.id}/pages/1`)} alt={doc.document_name} className="block h-auto w-full" />
        {mark?.polygons?.length && size && size[0] > 0 && (
          <svg viewBox={`0 0 ${size[0]} ${size[1]}`} className="pointer-events-none absolute inset-0 h-full w-full" aria-hidden="true">
            {mark.polygons.map((poly, idx) => (
              <polygon
                key={`p${idx}`}
                points={poly.map((n, i, all) => (i % 2 === 0 ? `${n},${all[i + 1]}` : "")).filter(Boolean).join(" ")}
                fill={QUOTE_FILL}
                stroke={QUOTE_STROKE}
                strokeWidth="2"
              />
            ))}
          </svg>
        )}
      </div>
    </div>
  );
}

/** One worksheet as the file lays it out: the column names, each row with its number, and the referenced row marked. */
function Sheet({ doc, page, mark }: { doc: DocumentDetail; page: number; mark: Locator | null }) {
  const [sheet, setSheet] = useState<WorksheetView | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    apiFetch<WorksheetView>(`/documents/${doc.id}/sheets/${page}`)
      .then(
        (res) => {
          if (!cancelled) setSheet(res);
        },
        (e: unknown) => {
          if (!cancelled) setError(e instanceof Error ? e.message : "The worksheet could not be shown.");
        },
      );
    return () => {
      cancelled = true;
    };
  }, [doc.id, page]);

  const rows = sheet?.rows ?? [];
  const header = sheet?.header_row ? rows.find((r) => r.row === sheet.header_row) : undefined;
  const columns: Array<{ col: number; name: string }> = (header?.cells_detail || []).map(([col, name]) => ({ col, name }));
  const notes = header ? rows.filter((r) => r.kind === "sheet_text" && r.row < header.row) : [];
  const body = header ? rows.filter((r) => r.kind === "sheet_row") : [];
  // A reference names a worksheet and a row. One that names only a row is read as being on the worksheet shown.
  const markHere = mark?.row != null && (!mark.sheet || mark.sheet === sheet?.sheet) ? mark : null;
  const isMarked = (row: number) => Boolean(markHere && markHere.row === row);

  return (
    <>
      <div className="scroll-thin overflow-x-auto">
        {error ? (
          <p role="alert" className="p-5 text-sm text-danger">
            {error}
          </p>
        ) : !sheet ? (
          <div className="space-y-2 p-5" aria-label="Loading worksheet" role="status">
            <Skeleton className="h-7 w-3/4" />
            <Skeleton className="h-4" />
            <Skeleton className="h-4 w-11/12" />
            <Skeleton className="h-4 w-4/5" />
          </div>
        ) : columns.length ? (
          <table className="w-full border-collapse text-left text-[13px]">
            <caption className="sr-only">{`Worksheet '${sheet.sheet}'`}</caption>
            {notes.length > 0 && (
              <thead>
                {notes.map((r) => (
                  <tr key={`note-${r.row}`}>
                    <td colSpan={columns.length + 1} className={cn("pb-1 pr-3 pl-4 pt-3 text-ink-3 italic", isMarked(r.row) && "bg-teal-100 not-italic")}>
                      <span className="mr-2 font-mono text-xs text-ink-4 not-italic">Row {r.row}</span>
                      {r.text}
                    </td>
                  </tr>
                ))}
              </thead>
            )}
            <thead>
              <tr className="border-y border-line bg-surface-2">
                <th scope="col" className="py-2 pr-2 pl-4 font-mono text-xs font-medium text-ink-3">
                  Row
                </th>
                {columns.map((c) => (
                  <th key={c.col} scope="col" className="px-3 py-2 font-mono text-xs font-medium whitespace-nowrap text-ink-3">
                    {c.name}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {body.map((r) => {
                const marked = isMarked(r.row);
                const byCol = new Map(r.cells_detail);
                return (
                  <tr key={r.row} className={cn("m-fade transition-colors duration-150", marked ? "bg-teal-100" : "hover:bg-canvas")} data-row={r.row}>
                    <td className={cn("tnum py-2 pr-2 pl-4 font-mono text-xs", marked ? "font-semibold text-teal-800" : "text-ink-4")}>{r.row}</td>
                    {columns.map((c) => (
                      <td key={c.col} className="px-3 py-2 whitespace-nowrap text-ink">
                        {byCol.get(c.col) ?? <span className="text-ink-4">—</span>}
                      </td>
                    ))}
                  </tr>
                );
              })}
            </tbody>
          </table>
        ) : (
          <div className="space-y-2 p-5 text-sm leading-relaxed text-ink-2">
            <p className="mb-3 text-xs text-ink-3">This worksheet has no table, so each line is kept as text.</p>
            {rows.map((r) => (
              <p key={r.row} className={cn("-mx-2 rounded-sm px-2 py-0.5 transition-colors duration-150", isMarked(r.row) && "bg-teal-100")}>
                <span className="mr-2 font-mono text-xs text-ink-4">Row {r.row}</span>
                {r.text}
              </p>
            ))}
          </div>
        )}
      </div>
      <p className="border-t border-line bg-surface px-4 py-2 text-xs text-ink-3">
        {sheet?.header_row ? `Column names come from row ${sheet.header_row} of the file. ` : ""}
        {markHere?.row && sheet ? (
          <>
            Marked: row {markHere.row}
            {markHere.cells ? ` (${markHere.cells})` : ""}.
          </>
        ) : (
          "Select an extracted item to mark its row."
        )}
      </p>
    </>
  );
}

/** A Word file: the passages stored from it, each with the paragraph it came from. */
function WordPassages({ doc, mark, chunkId }: { doc: DocumentDetail; mark: Locator | null; chunkId: number | null }) {
  const passages = doc.passages;
  const marked =
    (chunkId != null ? passages.find((p) => p.chunk_id === chunkId) : undefined) ?? (mark ? passages.find((p) => samePlace(p.locator, mark)) : undefined);
  return (
    <>
      <div className="scroll-thin max-h-[640px] space-y-2.5 overflow-y-auto bg-surface-2 p-3 sm:p-5">
        {passages.length ? (
          passages.map((p) => {
            const active = marked?.chunk_id === p.chunk_id;
            const label = passageLabel(p.locator);
            return (
              <div
                key={p.chunk_id}
                className={cn(
                  "m-fade rounded-md border px-4 py-3 transition-colors duration-200",
                  active ? "border-teal-300 bg-teal-50" : "border-line bg-surface",
                )}
                data-passage={p.chunk_id}
              >
                {p.section && <p className="mb-1 font-mono text-xs font-medium text-teal-700">{p.section}</p>}
                <p className="text-sm leading-relaxed text-ink">
                  {label && <span className="mr-2 font-mono text-xs text-ink-3">{label}</span>}
                  {p.text}
                </p>
              </div>
            );
          })
        ) : (
          <p className="text-sm text-ink-3">No text was stored from this file.</p>
        )}
      </div>
      <p className="border-t border-line bg-surface px-4 py-2 text-xs text-ink-3">
        Word files have no fixed pages, so each passage is referenced by its paragraph number.
        {marked?.locator ? ` Marked: ${passageLabel(marked.locator).toLowerCase()}.` : ""}
      </p>
    </>
  );
}

/** The worksheets of a workbook as tabs: the open one marked, each a direct way to it. */
function SheetTabs({ doc, page, onPageChange }: { doc: DocumentDetail; page: number; onPageChange: (page: number) => void }) {
  return (
    <div role="tablist" aria-label="Worksheets" className="no-scrollbar flex gap-1 overflow-x-auto border-b border-line bg-canvas px-2 py-1.5">
      {doc.sheets.map((s) => (
        <button
          key={s.page}
          type="button"
          role="tab"
          aria-selected={s.page === page}
          onClick={() => onPageChange(s.page)}
          className={cn(
            "inline-flex h-8 shrink-0 items-center gap-2 rounded-xs border px-3 text-[13px] font-medium whitespace-nowrap transition-colors duration-150 focus-visible:ring-2 focus-visible:ring-teal-500/50",
            s.page === page ? "border-line bg-surface text-ink shadow-xs" : "border-transparent text-ink-3 hover:bg-surface hover:text-ink",
          )}
        >
          {s.name}
          <span className="tnum font-mono text-xs text-ink-4">{s.data_rows}</span>
        </button>
      ))}
    </div>
  );
}

/**
 * The source file, opened at the place a reference points at.
 *
 * A PDF shows its page image with the quoted wording marked from the file's own text layer; an Excel workbook shows
 * the worksheet with the referenced row marked; a Word file lists its passages by paragraph. Everything shown is
 * rendered from what was uploaded and from what the reader stored for it.
 */
export function DocumentSourceViewer({
  doc,
  page,
  onPageChange,
  locator,
  chunkId,
  phrase,
  className,
}: {
  doc: DocumentDetail;
  page: number;
  onPageChange: (page: number) => void;
  /** The exact place a reference points at: a worksheet row, a paragraph, or a box on a page. */
  locator?: Locator | null;
  /** The stored passage to mark, when a reference has no finer locator than the page. */
  chunkId?: number | null;
  phrase?: string | null;
  className?: string;
}) {
  const kind = doc.source_kind;
  const pageCount = doc.page_count || 1;
  const chunk = chunkId != null ? doc.passages.find((p) => p.chunk_id === chunkId) : undefined;
  const mark: Locator | null = locator ?? chunk?.locator ?? null;

  if (doc.processing_status === "failed") {
    return (
      <div className={cn("rounded-lg border border-danger/30 bg-danger-tint p-6", className)} role="alert">
        <p className="font-display text-base font-semibold text-danger">This file could not be read.</p>
        <p className="mt-1.5 text-sm leading-relaxed text-ink-2">{doc.progress.error || "It was stored, but nothing was extracted from it."}</p>
        <a
          href={apiUrl(`/documents/${doc.id}/download`)}
          className="mt-4 inline-flex h-9 items-center gap-2 rounded-md border border-line-3 bg-surface px-3 text-[13px] font-semibold text-ink transition-colors duration-150 hover:bg-canvas"
        >
          <Download className="size-4" aria-hidden="true" /> Download the original file
        </a>
      </div>
    );
  }

  const isPdf = doc.page_images === "pdf";
  const rail = isPdf && pageCount > 1 && pageCount <= 40;
  const nav = (
    <Nav
      doc={doc}
      page={page}
      pageCount={pageCount}
      onPageChange={onPageChange}
      sheetName={doc.sheets.find((s) => s.page === page)?.name}
      trailing={
        isPdf && pageCount > 1 ? (
          <span className="mr-1 hidden font-mono text-xs text-ink-3 lg:inline">Page</span>
        ) : undefined
      }
    />
  );

  return (
    <section className={cn("flex min-w-0 flex-col overflow-hidden rounded-lg border border-line bg-surface shadow-xs", className)} aria-label={`Source file: ${doc.document_name}`} data-testid="source-viewer">
      {nav}
      {kind === "xlsx" && doc.sheets.length > 1 && <SheetTabs doc={doc} page={page} onPageChange={onPageChange} />}
      <div className="flex min-w-0 flex-1">
        {rail && <PageRail doc={doc} page={page} pageCount={pageCount} onPageChange={onPageChange} />}
        <div className="min-w-0 flex-1">
          {isPdf ? (
            // Keyed by page and quoted wording, so a new page never shows the previous page's marks while it loads.
            <PdfPage key={`${page}:${phrase ?? ""}`} doc={doc} page={page} mark={mark} phrase={phrase ?? null} />
          ) : doc.page_images === "image" ? (
            <ImagePage doc={doc} mark={mark} />
          ) : kind === "xlsx" ? (
            <Sheet key={page} doc={doc} page={page} mark={mark} />
          ) : (
            <WordPassages doc={doc} mark={mark} chunkId={chunk?.chunk_id ?? null} />
          )}
        </div>
      </div>
    </section>
  );
}
