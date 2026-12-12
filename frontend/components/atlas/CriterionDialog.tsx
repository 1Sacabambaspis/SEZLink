"use client";

import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import Link from "next/link";
import { Upload, X } from "lucide-react";
import { apiFetch, ApiError, toSourceRef } from "@/lib/api";
import type { CriterionResult, DocumentDetail, ReadinessStatus } from "@/lib/types";
import { Badge } from "@/components/signal/Badge";
import { Field } from "@/components/signal/Field";
import { Notice } from "@/components/signal/Layout";
import { StatusMark } from "@/components/signal/StatusMark";
import { Button } from "@/components/ui/button";
import { toast } from "sonner";
import { EvidenceSearchPanel } from "./EvidenceSearchPanel";
import { SourceReference } from "./SourceReference";

const STATUS_OPTIONS: Array<{ value: ReadinessStatus; label: string }> = [
  { value: "declared", label: "In place — we say so ourselves (no document confirmed yet)" },
  { value: "needs_verification", label: "A document exists, but it has not been checked yet" },
  { value: "absent", label: "Not currently in place" },
  { value: "not_applicable", label: "Not applicable to our industry" },
];

function SectionTitle({ children }: { children: string }) {
  return <h4 className="text-sm font-semibold text-ink">{children}</h4>;
}

/**
 * One readiness requirement: where it stands, the documents behind it, and the three honest ways to change it. Each
 * way says what it records: a passage you confirm, a file you attach, or your own declaration.
 */
export function CriterionDialog({
  criterion,
  smeId,
  canEdit,
  accepts,
  sizeLabel,
  onClose,
  onSaved,
}: {
  criterion: CriterionResult;
  smeId: number;
  canEdit: boolean;
  accepts: string;
  sizeLabel?: string;
  onClose: () => void;
  onSaved: () => Promise<void> | void;
}) {
  // For a verified requirement, or one with no information yet, nothing is pre-selected: changing the status must be
  // a deliberate choice, so that saving a note cannot quietly replace confirmed evidence with a declaration.
  const [status, setStatus] = useState<ReadinessStatus | "">(criterion.status === "missing" || criterion.status === "verified" ? "" : criterion.status);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [uploaded, setUploaded] = useState<{ id: number; name: string } | null>(null);
  const closeRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    closeRef.current?.focus();
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  const records = (criterion.evidence || []).filter((e): e is NonNullable<typeof e> & { document_id: number } => Boolean(e?.document_id));

  async function saveStatus() {
    setBusy(true);
    try {
      await apiFetch(`/smes/${smeId}/indicators`, {
        method: "PUT",
        body: JSON.stringify({
          code: criterion.code,
          dimension: criterion.dimension,
          value: status === "absent" ? "no" : note.trim() || "Updated in readiness assessment",
          note: note.trim() || null,
          verification_status: status,
        }),
      });
      toast.success(`Saved ${criterion.name} as your own declaration`);
      await onSaved();
      onClose();
    } catch (e) {
      toast.error(e instanceof ApiError ? e.message : "Could not save the status");
    } finally {
      setBusy(false);
    }
  }

  async function upload(file: File) {
    setBusy(true);
    try {
      const fd = new FormData();
      fd.append("file", file);
      fd.append("document_type", "evidence");
      fd.append("sme_id", String(smeId));
      fd.append("criterion_code", criterion.code);
      fd.append("page_number", "1");
      const res = await apiFetch<{ document: DocumentDetail }>("/documents/upload", { method: "POST", body: fd });
      setUploaded({ id: res.document.id, name: res.document.document_name });
      toast.success(`${file.name} is linked to ${criterion.name} as confirmed by you`);
      await onSaved();
    } catch (e) {
      toast.error(e instanceof ApiError ? e.message : "The file could not be read, so nothing was linked");
    } finally {
      setBusy(false);
    }
  }

  // Through a portal, so the dialog sits above the fixed sidebar and top bar whatever its page has open.
  return createPortal(
    <div className="m-fade fixed inset-0 z-50 flex items-start justify-center overflow-y-auto bg-navy-950/70 p-4 backdrop-blur-[2px] sm:items-center sm:p-6" data-testid="criterion-dialog">
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="criterion-dialog-title"
        className="m-pop my-auto w-full max-w-2xl rounded-xl bg-surface shadow-pop"
      >
        <div className="flex items-start justify-between gap-4 border-b border-line px-6 py-5">
          <div className="min-w-0">
            <p className="font-mono text-xs text-ink-3">Readiness requirement · {criterion.code}</p>
            <h3 id="criterion-dialog-title" className="mt-1 font-display text-xl font-semibold leading-7 tracking-[-0.01em] text-ink">
              {criterion.name}
            </h3>
            <p className="mt-1.5 text-sm leading-relaxed text-ink-2">{criterion.description}</p>
            {criterion.evidence_hint && <p className="mt-1 text-sm leading-relaxed text-ink-3">What counts as evidence: {criterion.evidence_hint}</p>}
          </div>
          <button
            ref={closeRef}
            type="button"
            onClick={onClose}
            className="inline-flex size-9 shrink-0 items-center justify-center rounded-md text-ink-3 transition-colors duration-150 hover:bg-surface-2 hover:text-ink focus-visible:ring-2 focus-visible:ring-teal-500/50"
            aria-label="Close"
          >
            <X className="size-4" aria-hidden="true" />
          </button>
        </div>

        <div className="space-y-6 px-6 py-6">
          <section className="space-y-2.5" aria-label="Where this requirement stands">
            <SectionTitle>Where it stands</SectionTitle>
            <div className="flex flex-wrap items-center gap-2.5">
              <StatusMark status={criterion.status} label={criterion.status_label} />
              <span className="min-w-0 flex-1 text-sm leading-relaxed text-ink-2 basis-60">{criterion.reason || criterion.recommendation}</span>
            </div>
            {records.length > 0 && (
              <ul className="space-y-1.5">
                {records.map((r, i) => (
                  <li key={r.id ?? i} className="flex flex-wrap items-center gap-2 rounded-md border border-line bg-canvas px-3 py-2">
                    <SourceReference source={toSourceRef(r)} showDocument />
                    {r.origin_label && <Badge tone={criterion.status === "verified" ? "success" : "neutral"}>{r.origin_label}</Badge>}
                    {r.verified_by && (
                      <span className="text-xs text-ink-3">
                        confirmed by {r.verified_by}
                        {r.verification_date ? ` on ${r.verification_date}` : ""}
                      </span>
                    )}
                  </li>
                ))}
              </ul>
            )}
          </section>

          {!canEdit && (
            <Notice tone="info" role="note">
              You are signed in as a viewer, so you can read this requirement but cannot change it.
            </Notice>
          )}

          {canEdit && (
            <>
              <EvidenceSearchPanel
                target={{ kind: "criterion", code: criterion.code, name: criterion.name }}
                initialQuery={[criterion.name, criterion.evidence_hint].filter(Boolean).join(". ")}
                autoSearch
                embedded
                onDecision={async () => {
                  await onSaved();
                }}
              />

              <section className="space-y-2.5" aria-label="Upload a document for this requirement">
                <SectionTitle>Or upload a document for this requirement</SectionTitle>
                <p className="text-sm leading-relaxed text-ink-2">
                  The file is stored, read and counted as evidence for this requirement as soon as it is read, recorded as confirmed by you with your name and today&apos;s
                  date. Anything else the reader finds in it is not added to your profile until you confirm it.
                </p>
                <div className="flex flex-wrap items-center gap-3">
                  <Button variant="secondary" asChild>
                    <label className="cursor-pointer">
                      <Upload className="size-4" aria-hidden="true" />
                      <span>{busy ? "Reading the file…" : "Choose a file"}</span>
                      <input
                        type="file"
                        accept={accepts}
                        disabled={busy}
                        onChange={(e) => {
                          const f = e.target.files?.[0];
                          if (f) void upload(f);
                          e.target.value = "";
                        }}
                        className="sr-only"
                        aria-label="Upload a document for this requirement"
                      />
                    </label>
                  </Button>
                  {sizeLabel && <span className="text-xs text-ink-3">PDF, Word or Excel, up to {sizeLabel}</span>}
                </div>
                {uploaded && (
                  <Link href={`/analysis?evdoc=${uploaded.id}`} className="inline-flex items-center gap-1 rounded-sm text-sm font-medium text-teal-700 hover:underline">
                    Review what the reader found in {uploaded.name}
                  </Link>
                )}
              </section>

              <section className="space-y-5 border-t border-line pt-6" aria-label="Declare the status yourself">
                <div className="space-y-1.5">
                  <SectionTitle>Or tell us the status yourself</SectionTitle>
                  <p className="text-sm leading-relaxed text-ink-2">
                    This is recorded as your own declaration. It is not verified evidence, it earns less credit until a document is confirmed, and any document earlier
                    linked here stops counting for it.
                  </p>
                </div>
                <Field label="Status of this practice in your business" htmlFor="criterion-status">
                  <select id="criterion-status" value={status} onChange={(e) => setStatus(e.target.value as ReadinessStatus)} className="input">
                    <option value="">{criterion.status === "verified" ? "Keep as verified (choose below to change it)" : "Choose a status"}</option>
                    {STATUS_OPTIONS.map((o) => (
                      <option key={o.value} value={o.value}>
                        {o.label}
                      </option>
                    ))}
                  </select>
                </Field>
                <Field label="Business note" htmlFor="criterion-note" hint="Optional. Describe your current process or an internal reference.">
                  <input id="criterion-note" value={note} onChange={(e) => setNote(e.target.value)} placeholder="Describe your current process or internal reference…" className="input" />
                </Field>
                <Button disabled={busy || status === ""} onClick={() => void saveStatus()}>
                  {busy ? "Saving…" : "Save as my declaration"}
                </Button>
              </section>
            </>
          )}
        </div>
      </div>
    </div>,
    document.body,
  );
}
