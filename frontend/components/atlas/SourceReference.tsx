"use client";

import { FileText } from "lucide-react";
import { cn } from "@/lib/utils";
import { describeSource, sourceHref } from "@/lib/api";
import type { Locator, SourceRef } from "@/lib/types";

const BASE = "inline-flex max-w-full items-center gap-1.5 rounded-xs font-mono text-xs font-medium";

/**
 * Where something came from, in words ("Page 3", "Sheet 'Machines', row 4 (A4:F4)"), as a link that opens the file
 * at that spot. It shows only the position the record actually holds.
 */
export function SourceReference({
  source,
  page,
  onOpen,
  showDocument = false,
  tone = "teal",
  className,
}: {
  source?: SourceRef | Locator | null;
  page?: number | null;
  onOpen?: () => void;
  showDocument?: boolean;
  tone?: "teal" | "ink";
  className?: string;
}) {
  const label = describeSource(source, page);
  const name = source && "document_name" in source ? source.document_name : null;
  const body = (
    <>
      <FileText className="size-3.5 shrink-0" aria-hidden="true" />
      <span className="truncate">{label}</span>
      {showDocument && name && <span className="truncate text-ink-3">· {name}</span>}
    </>
  );
  const linkTone = tone === "teal" ? "text-teal-700 transition-colors hover:text-teal-800 hover:underline" : "text-ink-2 transition-colors hover:text-teal-700";
  if (onOpen) {
    return (
      <button type="button" onClick={onOpen} className={cn(BASE, linkTone, "text-left outline-none focus-visible:ring-2 focus-visible:ring-teal-500/50", className)} title={`Open at ${label.toLowerCase()}`}>
        {body}
      </button>
    );
  }
  if (source && "document_id" in source) {
    return (
      <a href={sourceHref(source as SourceRef)} target="_blank" rel="noopener noreferrer" className={cn(BASE, linkTone, "text-left outline-none focus-visible:ring-2 focus-visible:ring-teal-500/50", className)} title="Open the file at this spot in a new tab">
        {body}
      </a>
    );
  }
  return <span className={cn(BASE, "text-ink-3", className)}>{body}</span>;
}
