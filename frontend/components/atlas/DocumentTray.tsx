"use client";

import { FileSpreadsheet, FileText, FileType2, Image as ImageIcon, type LucideIcon } from "lucide-react";
import { cn } from "@/lib/utils";

export type DocKind = "pdf" | "docx" | "xlsx" | "image";

const KIND: Record<DocKind, { label: string; icon: LucideIcon; extent: (n: number) => string }> = {
  pdf: { label: "PDF", icon: FileText, extent: (n) => `${n} ${n === 1 ? "page" : "pages"}` },
  docx: { label: "Word", icon: FileType2, extent: () => "by paragraph" },
  xlsx: { label: "Excel", icon: FileSpreadsheet, extent: (n) => `${n} ${n === 1 ? "worksheet" : "worksheets"}` },
  image: { label: "Image", icon: ImageIcon, extent: () => "1 page" },
};

export function kindOf(sourceKind: string | null | undefined): DocKind {
  return sourceKind === "docx" || sourceKind === "xlsx" || sourceKind === "image" ? sourceKind : "pdf";
}

export function kindLabel(sourceKind: string | null | undefined): string {
  return KIND[kindOf(sourceKind)].label;
}

/** "12 pages", "3 worksheets": the extent of a file by its kind, or "Not read" when nothing was counted. */
export function kindExtent(sourceKind: string | null | undefined, pageCount: number | null): string {
  if (!pageCount) return "Not read";
  return KIND[kindOf(sourceKind)].extent(pageCount);
}

export interface TrayItem {
  id: number;
  document_name: string;
  page_count: number | null;
  processing_status: string;
  source_kind?: string | null;
  opportunity_code?: string | null;
}

/**
 * The files on record, as one wrapping row of chips; the open file is marked. Where a row will not fit (a phone),
 * the same choice is a single select-like control, so no file name is ever cut off to make room.
 */
export function DocumentTray({
  label,
  items,
  activeId,
  onSelect,
  selectId,
  empty = "No documents yet.",
}: {
  label: string;
  items: TrayItem[];
  activeId: number | null;
  onSelect: (id: number) => void;
  selectId: string;
  empty?: string;
}) {
  if (!items.length) return <p className="text-sm text-ink-3">{empty}</p>;
  return (
    <>
      <div className="hidden flex-wrap gap-2 sm:flex" role="group" aria-label={label}>
        {items.map((d) => {
          const active = d.id === activeId;
          const kind = KIND[kindOf(d.source_kind)];
          const failed = d.processing_status === "failed";
          return (
            <button
              key={d.id}
              type="button"
              onClick={() => onSelect(d.id)}
              aria-current={active ? "true" : undefined}
              title={d.document_name}
              className={cn(
                "inline-flex h-10 max-w-full items-center gap-2 rounded-md border pr-3 pl-2.5 text-left outline-none transition-[background-color,border-color,box-shadow] duration-150 focus-visible:ring-2 focus-visible:ring-teal-500/50",
                active ? "border-teal-500 bg-teal-50 shadow-[inset_0_0_0_1px_var(--color-teal-500)]" : "border-line-3 bg-surface hover:border-ink-3 hover:bg-canvas",
              )}
            >
              <kind.icon className={cn("size-4 shrink-0", active ? "text-teal-700" : "text-ink-3")} aria-hidden="true" />
              <span className="min-w-0">
                <span className={cn("block truncate text-sm font-medium", active ? "text-teal-900" : "text-ink")}>{d.document_name}</span>
                <span className={cn("block truncate font-mono text-xs", failed ? "text-danger" : active ? "text-teal-700" : "text-ink-3")}>
                  {kind.label} · {failed ? "Could not be read" : kind.extent(d.page_count || 0)}
                </span>
              </span>
            </button>
          );
        })}
      </div>
      <div className="sm:hidden">
        <label htmlFor={selectId} className="sr-only">
          {label}
        </label>
        <select
          id={selectId}
          value={activeId ?? ""}
          onChange={(e) => onSelect(Number(e.target.value))}
          className="input input-sm w-full"
        >
          {items.map((d) => (
            <option key={d.id} value={d.id}>
              {d.document_name}
            </option>
          ))}
        </select>
      </div>
    </>
  );
}
