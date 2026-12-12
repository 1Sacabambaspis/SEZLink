"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { Dialog as DialogPrimitive } from "radix-ui";
import { CornerDownLeft, FileText, ListChecks, Search, Target } from "lucide-react";
import { cn } from "@/lib/utils";
import { apiFetch } from "@/lib/api";

export interface SearchResults {
  opportunities: Array<{ id: number; code: string; title: string; district_name: string }>;
  documents: Array<{ id: number; document_name: string; document_type: string }>;
  criteria: Array<{ code: string; name: string; dimension: string }>;
}

const EMPTY: SearchResults = { opportunities: [], documents: [], criteria: [] };

/**
 * Search across the workspace: opportunities, readiness requirements and documents, each opening where it lives.
 * Opens from the top bar or with Ctrl/⌘ K. Arrow keys move through the results; Enter opens one; Escape closes.
 */
export function CommandSearch({ open, onOpenChange }: { open: boolean; onOpenChange: (open: boolean) => void }) {
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<SearchResults>(EMPTY);
  const [searching, setSearching] = useState(false);
  const [failed, setFailed] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);
  const listRef = useRef<HTMLDivElement>(null);

  // A dialog opened from nowhere starts with an empty box: the query is cleared when it opens.
  const [seenOpen, setSeenOpen] = useState(open);
  if (open !== seenOpen) {
    setSeenOpen(open);
    if (open) setQuery("");
  }

  const term = query.trim();
  const short = term.length < 2;

  // Each keystroke starts a timer; only the last one in a run sends a request.
  useEffect(() => {
    if (short) return;
    let cancelled = false;
    const timer = window.setTimeout(() => {
      setSearching(true);
      apiFetch<SearchResults>(`/search?q=${encodeURIComponent(term)}`)
        .then(
          (res) => {
            if (cancelled) return;
            setResults(res);
            setFailed(false);
          },
          () => {
            if (cancelled) return;
            setResults(EMPTY);
            setFailed(true);
          },
        )
        .finally(() => {
          if (!cancelled) setSearching(false);
        });
    }, 220);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [term, short]);

  // What is on screen follows from the query: too short to search shows nothing and claims no failure.
  const shown = short ? EMPTY : results;
  const didFail = !short && failed;
  const busy = searching && !short;

  // The dialog takes focus on open; the input is the next thing to hold it.
  useEffect(() => {
    if (!open) return;
    const timer = window.setTimeout(() => inputRef.current?.focus(), 30);
    return () => window.clearTimeout(timer);
  }, [open]);

  const groups: Array<{ title: string; icon: typeof Target; rows: Array<{ key: string; href: string; label: string; meta?: string }> }> = [
    {
      title: "Opportunities",
      icon: Target,
      rows: shown.opportunities.map((o) => ({ key: `o${o.id}`, href: `/opportunities?selected=${o.id}`, label: o.title, meta: `${o.code} · ${o.district_name}` })),
    },
    {
      title: "Readiness requirements",
      icon: ListChecks,
      rows: shown.criteria.map((c) => ({ key: `c${c.code}`, href: `/readiness#${c.code}`, label: c.name, meta: c.dimension.replace(/_/g, " ") })),
    },
    {
      title: "Documents",
      icon: FileText,
      rows: shown.documents.map((d) => ({
        key: `d${d.id}`,
        href: d.document_type === "procurement" ? `/analysis?tab=tender&doc=${d.id}` : `/analysis?evdoc=${d.id}`,
        label: d.document_name,
        meta: d.document_type === "procurement" ? "Buyer tender" : "Supporting document",
      })),
    },
  ];
  const total = groups.reduce((n, g) => n + g.rows.length, 0);

  function moveFocus(event: React.KeyboardEvent, direction: 1 | -1) {
    const links = Array.from(listRef.current?.querySelectorAll<HTMLAnchorElement>("a[href]") ?? []);
    if (!links.length) return;
    const at = links.findIndex((a) => a === document.activeElement);
    const next = at + direction;
    if (next < 0) inputRef.current?.focus();
    else if (next < links.length) {
      event.preventDefault();
      links[next].focus();
    }
  }

  return (
    <DialogPrimitive.Root open={open} onOpenChange={onOpenChange}>
      <DialogPrimitive.Portal>
        <DialogPrimitive.Overlay className="fixed inset-0 z-50 bg-navy-950/45 duration-200 data-open:animate-in data-open:fade-in-0 data-closed:animate-out data-closed:fade-out-0 supports-backdrop-filter:backdrop-blur-[3px]" />
        <DialogPrimitive.Content
          className="fixed top-[12vh] left-1/2 z-50 m-pop w-[calc(100%-2rem)] max-w-xl -translate-x-1/2 overflow-hidden rounded-lg bg-surface text-ink shadow-pop outline-none"
          aria-describedby={undefined}
          onOpenAutoFocus={(event) => event.preventDefault()}
        >
          <DialogPrimitive.Title className="sr-only">Search the workspace</DialogPrimitive.Title>
          <div className="flex h-14 items-center gap-3 border-b border-line px-4">
            <Search className="size-[18px] shrink-0 text-ink-3" aria-hidden="true" />
            <input
              ref={inputRef}
              type="text"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              onKeyDown={(event) => {
                if (event.key === "ArrowDown") moveFocus(event, 1);
                if (event.key === "Enter") {
                  const first = listRef.current?.querySelector<HTMLAnchorElement>("a[href]");
                  if (first && event.target === inputRef.current) {
                    event.preventDefault();
                    first.click();
                  }
                }
              }}
              placeholder="Search opportunities, requirements or documents…"
              aria-label="Search the workspace"
              aria-autocomplete="list"
              autoComplete="off"
              spellCheck={false}
              className="h-full min-w-0 flex-1 bg-transparent text-base text-ink outline-none placeholder:text-ink-4"
            />
            {busy && (
              <span role="status" className="text-xs text-ink-3">
                Searching…
              </span>
            )}
            <kbd className="hidden rounded-xs border border-line bg-surface-2 px-1.5 py-0.5 font-mono text-xs text-ink-3 sm:inline">Esc</kbd>
          </div>

          <div ref={listRef} className="max-h-[min(58vh,520px)] overflow-y-auto p-2">
            {short && (
              <p className="px-3 py-8 text-center text-sm text-ink-3">Type at least two letters to search everything in this workspace.</p>
            )}
            {!short && didFail && (
              <p role="alert" className="px-3 py-8 text-center text-sm text-ink-3">
                The search could not run just now. Try again in a moment.
              </p>
            )}
            {!short && !didFail && !busy && total === 0 && (
              <p className="px-3 py-8 text-center text-sm text-ink-3">Nothing in this workspace matches “{term}”.</p>
            )}
            {groups.map((group) =>
              group.rows.length ? (
                <div key={group.title} className="mb-1 last:mb-0">
                  <p className="px-3 pt-2 pb-1 font-mono text-xs font-medium tracking-[0.04em] text-ink-3 uppercase">{group.title}</p>
                  <ul>
                    {group.rows.map((row) => (
                      <li key={row.key}>
                        <Link
                          href={row.href}
                          onClick={() => onOpenChange(false)}
                          onKeyDown={(event) => {
                            if (event.key === "ArrowDown") moveFocus(event, 1);
                            if (event.key === "ArrowUp") moveFocus(event, -1);
                          }}
                          className="flex items-center gap-3 rounded-sm px-3 py-2 outline-none transition-colors duration-100 hover:bg-teal-50 focus-visible:bg-teal-50"
                        >
                          <group.icon className="size-4 shrink-0 text-teal-700" aria-hidden="true" />
                          <span className="min-w-0 flex-1">
                            <span className="block truncate text-sm font-medium text-ink">{row.label}</span>
                            {row.meta && <span className="block truncate text-xs text-ink-3">{row.meta}</span>}
                          </span>
                          <CornerDownLeft className="size-3.5 shrink-0 text-ink-4 opacity-0 focus-visible:opacity-100" aria-hidden="true" />
                        </Link>
                      </li>
                    ))}
                  </ul>
                </div>
              ) : null,
            )}
          </div>

          <div className={cn("flex items-center gap-5 border-t border-line bg-canvas px-4 py-2 font-mono text-xs text-ink-3", total === 0 && "hidden")}>
            <span className="inline-flex items-center gap-1.5">
              <kbd className="rounded-xs border border-line-2 bg-surface px-1">↓</kbd>
              <kbd className="rounded-xs border border-line-2 bg-surface px-1">↑</kbd> move
            </span>
            <span className="inline-flex items-center gap-1.5">
              <kbd className="rounded-xs border border-line-2 bg-surface px-1">Enter</kbd> open
            </span>
          </div>
        </DialogPrimitive.Content>
      </DialogPrimitive.Portal>
    </DialogPrimitive.Root>
  );
}
