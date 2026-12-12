"use client";

import { Suspense, useCallback, useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import { sourcePosition } from "@/lib/api";
import type { SourceRef } from "@/lib/types";
import { EvidenceWorkspace, toSourceMark, type SourceMark } from "@/components/atlas/EvidenceWorkspace";
import { TenderWorkspace, type TenderLink } from "@/components/atlas/TenderWorkspace";
import { PageHeader, PageSkeleton } from "@/components/signal/Layout";
import { Segmented } from "@/components/signal/Segmented";

type Mode = "business" | "tender";

function numberParam(value: string | null): number | null {
  const n = value ? Number(value) : NaN;
  return Number.isFinite(n) && n > 0 ? n : null;
}

function AnalysisInner() {
  const searchParams = useSearchParams();
  const evdoc = numberParam(searchParams.get("evdoc"));
  const tenderdoc = numberParam(searchParams.get("doc"));
  const [mode, setMode] = useState<Mode>(searchParams.get("tab") === "tender" || (!evdoc && tenderdoc) ? "tender" : "business");

  // Where each workspace should open: the document, and the place in it that a link asked to show.
  const [evDocId, setEvDocId] = useState<number | null>(evdoc);
  const [evMark, setEvMark] = useState<SourceMark | null>(() => {
    const row = numberParam(searchParams.get("row"));
    const para = numberParam(searchParams.get("para"));
    return row || para ? { page: numberParam(searchParams.get("page")), row, para } : null;
  });
  const [tenderDocId, setTenderDocId] = useState<number | null>(tenderdoc);
  const [tenderPage, setTenderPage] = useState<number>(numberParam(searchParams.get("page")) ?? 1);
  const [tenderLink, setTenderLink] = useState<TenderLink | null>(() =>
    tenderdoc ? { docId: tenderdoc, page: numberParam(searchParams.get("page")), locator: null, chunkId: null } : null,
  );

  // Any reference on any page can be opened here at its exact place.
  const openSource = useCallback((source: SourceRef) => {
    const pos = sourcePosition(source);
    if (source.document_type === "procurement") {
      setTenderDocId(source.document_id);
      setTenderPage(pos.page ?? 1);
      setTenderLink({ docId: source.document_id, page: pos.page ?? 1, locator: source.locator ?? null, chunkId: null });
      setMode("tender");
    } else {
      setEvDocId(source.document_id);
      setEvMark(toSourceMark(source));
      setMode("business");
    }
  }, []);

  useEffect(() => {
    const params = new URLSearchParams();
    if (mode === "business") {
      if (evDocId) params.set("evdoc", String(evDocId));
    } else {
      params.set("tab", "tender");
      if (tenderDocId) params.set("doc", String(tenderDocId));
      if (tenderPage > 1) params.set("page", String(tenderPage));
    }
    const query = params.toString();
    window.history.replaceState(null, "", query ? `/analysis?${query}` : "/analysis");
  }, [mode, evDocId, tenderDocId, tenderPage]);

  return (
    <div className="space-y-6">
      <PageHeader
        title="Documents & review"
        description="Upload your business records and confirm what they prove, or open a buyer tender and check every requirement against the clause it was read from."
        actions={
          <Segmented<Mode>
            label="Document workspace"
            value={mode}
            onChange={setMode}
            panelId="document-workspace"
            options={[
              { value: "business", label: "Supporting documents" },
              { value: "tender", label: "Buyer tenders" },
            ]}
          />
        }
      />

      <div key={mode} id="document-workspace" role="tabpanel" className="tab-panel">
        {mode === "business" ? (
          <EvidenceWorkspace
            docId={evDocId}
            mark={evMark}
            onSelectDoc={(id) => {
              setEvDocId(id);
              setEvMark(null);
            }}
            onOpenSource={openSource}
          />
        ) : (
          <TenderWorkspace
            docId={tenderDocId}
            link={tenderLink}
            onSelectDoc={(id) => {
              setTenderDocId(id);
              setTenderPage(1);
            }}
            onPageShown={setTenderPage}
            onOpenSource={openSource}
          />
        )}
      </div>
    </div>
  );
}

export default function AnalysisPage() {
  return (
    <Suspense fallback={<PageSkeleton figures={3} />}>
      <AnalysisInner />
    </Suspense>
  );
}
