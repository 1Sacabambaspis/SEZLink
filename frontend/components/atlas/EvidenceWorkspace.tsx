"use client";

import { useState } from "react";
import { apiFetch, ApiError, useApi } from "@/lib/api";
import { useSession } from "@/lib/session";
import type { DocumentDetail, SourceRef, SystemCapabilities } from "@/lib/types";
import { Card } from "@/components/signal/Card";
import { ErrorState, LoadError, PageSkeleton } from "@/components/signal/Layout";
import { toast } from "sonner";
import { DocumentTray, type TrayItem } from "./DocumentTray";
import { EvidenceDocumentPanel, type SourceMark } from "./EvidenceDocumentPanel";
import { EvidenceSearchPanel } from "./EvidenceSearchPanel";
import { UploadButton } from "./UploadButton";

export type { SourceMark };

interface DocListResponse {
  items: TrayItem[];
  total: number;
}

/** What a link into a document asked to show, as the viewer understands it. */
export function toSourceMark(source: SourceRef): SourceMark {
  const loc = source.locator;
  return {
    page: loc?.page ?? source.page ?? null,
    row: loc?.row ?? source.row ?? null,
    para: loc?.paragraph ?? loc?.paragraphs?.[0] ?? null,
  };
}

/**
 * The document workspace for a business's own files: upload, see how each file was read and what was found in it,
 * confirm what is right, and search across all of them.
 */
export function EvidenceWorkspace({
  docId,
  mark,
  onSelectDoc,
  onOpenSource,
}: {
  docId: number | null;
  /** A place in the open document that a link asked to show. */
  mark: SourceMark | null;
  onSelectDoc: (id: number) => void | Promise<void>;
  onOpenSource: (source: SourceRef) => void;
}) {
  const { canEdit } = useSession();
  const { data: evList, error: listError, reload: reloadEvList } = useApi<DocListResponse>("/documents?document_type=evidence");
  const { data: caps } = useApi<SystemCapabilities>("/system/capabilities");
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // Until one is chosen, the first document is the one shown.
  const activeId = docId ?? evList?.items[0]?.id ?? null;

  const reader = caps?.document_intelligence;
  const accepts = reader?.accepts?.length ? reader.accepts.join(",") : ".pdf,.docx,.xlsx";
  const sizeLabel = caps?.limits?.max_upload_label;

  const { data: evDoc, loading, error: docError, reload: reloadEvDoc } = useApi<DocumentDetail>(activeId ? `/documents/${activeId}` : null);

  async function upload(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    setUploading(true);
    setError(null);
    try {
      const fd = new FormData();
      fd.append("file", file);
      fd.append("document_type", "evidence");
      const res = await apiFetch<{ document: DocumentDetail }>("/documents/upload", { method: "POST", body: fd });
      toast.success(`Read ${file.name}. Check what was found before confirming anything.`);
      await reloadEvList();
      onSelectDoc(res.document.id);
    } catch (err) {
      const message = err instanceof ApiError ? err.message : "The file could not be read.";
      setError(message);
      toast.error(message);
      // A file that could not be read is still stored, so that its owner can see it listed with the reason.
      const failedId = err instanceof ApiError ? (err.detail?.document_id as number | undefined) : undefined;
      await reloadEvList();
      if (failedId) onSelectDoc(failedId);
    } finally {
      setUploading(false);
    }
  }

  const files = evList?.items.length ?? 0;

  return (
    <div className="space-y-5">
      {/* The files on record, and the way to add one: the page's one primary action */}
      <Card className="space-y-3 p-4">
        <div className="flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
          <div className="min-w-0 flex-1">
            <p className="mb-2.5 text-[13px] font-medium text-ink-3">
              Your documents · <span className="tnum font-mono text-ink-2">{files}</span>
            </p>
            <DocumentTray label="Your documents" items={evList?.items ?? []} activeId={activeId} onSelect={(id) => void onSelectDoc(id)} selectId="evidence-document" empty="No supporting documents yet. Upload one to start." />
          </div>
          {canEdit ? (
            <UploadButton label="Upload a document" busyLabel="Reading the file…" busy={uploading} accepts={accepts} inputLabel="Upload a business document" onChange={(e) => void upload(e)} className="shrink-0" />
          ) : (
            <p className="shrink-0 text-[13px] text-ink-3">You are signed in as a viewer, so you cannot upload files.</p>
          )}
        </div>
        {/* Real state: the bar moves only while a file is actually being read */}
        {uploading && (
          <div className="progress-line m-fade" role="status" aria-label="Reading the file">
            <span className="sr-only">Reading the file…</span>
          </div>
        )}
      </Card>

      {error && (
        <ErrorState title="The file could not be read" message={error} onRetry={() => setError(null)} />
      )}
      {listError && <LoadError error={listError} title="Your documents could not be listed" onRetry={() => void reloadEvList()} />}

      <p className="text-[13px] leading-relaxed text-ink-3">
        {reader &&
          (reader.configured
            ? `Files are read by ${reader.engine_label}. What it reads is shown for your review and is not verified until you confirm it.`
            : "Files are read by a local reader: it uses the text already in the file, so scanned copies and photos cannot be read yet.")}
        {sizeLabel ? ` PDF, Word or Excel, up to ${sizeLabel}.` : ""} Files you upload stay private to your business.
      </p>

      {loading || !evDoc ? (
        docError ? (
          <LoadError error={docError} title="The document could not be opened" onRetry={() => void reloadEvDoc()} />
        ) : activeId ? (
          <PageSkeleton figures={3} />
        ) : (
          <Card className="flex flex-col items-center px-6 py-14 text-center">
            <p className="font-display text-lg font-semibold text-ink">No document is open</p>
            <p className="mt-1 max-w-md text-sm leading-relaxed text-ink-3">Upload a certificate, equipment list or maintenance schedule, and everything read from it appears here for you to confirm.</p>
          </Card>
        )
      ) : (
        <EvidenceDocumentPanel
          key={evDoc.id}
          doc={evDoc}
          mark={mark}
          canEdit={canEdit}
          onConfirmed={reloadEvDoc}
          below={<EvidenceSearchPanel onOpenSource={onOpenSource} />}
        />
      )}

      {!evDoc && <EvidenceSearchPanel onOpenSource={onOpenSource} />}
    </div>
  );
}
