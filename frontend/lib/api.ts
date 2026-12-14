"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import type { EvidenceRef, Locator, SourceRef } from "./types";

const API_BASE = process.env.NEXT_PUBLIC_API_BASE || "/api/v1";

/** For the person using the workspace. The developer hint lives in the error view's expandable technical detail. */
export const API_UNREACHABLE_MESSAGE =
  "SEZLink's data service is not answering. Nothing has been lost: try again in a moment.";
export const API_UNREACHABLE_HINT = "The web page loaded but its API did not answer. Start both with ./dev.sh from the project folder.";

export class ApiError extends Error {
  status: number;
  code: string;
  /** The rest of the API's error object, when it carried more than a code and a message (for example a document id). */
  detail?: Record<string, unknown>;

  constructor(status: number, code: string, message: string, detail?: Record<string, unknown>) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.detail = detail;
  }

  /** The API never answered, as opposed to answering with an error. */
  get unreachable(): boolean {
    return this.code === "network_error" || this.code === "api_unreachable";
  }
}

/** Title and message for the notice shown when a request fails. */
export function describeError(
  err: unknown,
  fallback: { title: string; message: string }
): { title: string; message: string; hint?: string; unreachable: boolean } {
  if (err instanceof ApiError) {
    return {
      title: fallback.title,
      message: err.message,
      // What a developer needs to fix it, kept out of the sentence a business owner reads.
      hint: err.unreachable ? API_UNREACHABLE_HINT : undefined,
      unreachable: err.unreachable,
    };
  }
  return { ...fallback, unreachable: false };
}

async function readError(res: Response): Promise<{ code: string; message: string; detail?: Record<string, unknown> }> {
  const fallback = { code: `http_${res.status}`, message: `The request failed (HTTP ${res.status}).` };
  if (!(res.headers.get("content-type") || "").includes("application/json")) {
    // A bodiless 5xx comes from the web server, which could not hand the request to the API.
    return res.status >= 500 ? { code: "api_unreachable", message: API_UNREACHABLE_MESSAGE } : fallback;
  }
  try {
    const payload = await res.json();
    if (payload?.error?.message) {
      const rest = { ...payload.error };
      delete rest.code;
      delete rest.message;
      return { code: payload.error.code || fallback.code, message: payload.error.message, detail: rest };
    }
    if (typeof payload?.detail === "string") {
      return { ...fallback, message: payload.detail };
    }
  } catch {
    // fall through to the generic message
  }
  return fallback;
}

export async function apiFetch<T = unknown>(
  path: string,
  options: RequestInit = {}
): Promise<T> {
  const url = path.startsWith("http") ? path : `${API_BASE}${path}`;
  const isForm = typeof FormData !== "undefined" && options.body instanceof FormData;
  const headers = new Headers(options.headers || {});
  if (!isForm && !headers.has("Content-Type") && options.body) {
    headers.set("Content-Type", "application/json");
  }
  let res: Response;
  try {
    res = await fetch(url, {
      ...options,
      headers,
      credentials: "include",
    });
  } catch {
    throw new ApiError(0, "network_error", API_UNREACHABLE_MESSAGE);
  }
  if (!res.ok) {
    const { code, message, detail } = await readError(res);
    throw new ApiError(res.status, code, message, detail);
  }
  const ct = res.headers.get("content-type") || "";
  if (ct.includes("application/json")) {
    return (await res.json()) as T;
  }
  return (await res.text()) as unknown as T;
}

export function apiUrl(path: string): string {
  return `${API_BASE}${path}`;
}

/**
 * Fetches `path` whenever it changes. `loading` is true from the moment a path is asked for until the request for
 * exactly that path has answered, so a late answer to an earlier path is never mistaken for the current one.
 * `data` from an earlier path stays visible while the next one loads, as before. `reload()` asks again and returns
 * a promise that settles when that request has answered.
 */
export function useApi<T>(path: string | null) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  // The request whose answer is on screen; `loading` follows from comparing it with what is being asked now.
  const [settled, setSettled] = useState<{ path: string; attempt: number } | null>(null);
  const [attempt, setAttempt] = useState(0);
  const waiters = useRef<Array<{ attempt: number; resolve: () => void }>>([]);

  useEffect(() => {
    if (!path) return;
    let cancelled = false;
    apiFetch<T>(path)
      .then(
        (res) => {
          if (cancelled) return;
          setData(res);
          setError(null);
          setSettled({ path, attempt });
        },
        (e: unknown) => {
          if (cancelled) return;
          setError(e instanceof ApiError ? e : new ApiError(0, "network_error", String(e)));
          setSettled({ path, attempt });
        },
      )
      .finally(() => {
        // Whoever asked for this attempt is told it has answered, even if a newer attempt has replaced it on screen.
        waiters.current = waiters.current.filter((w) => {
          if (w.attempt !== attempt) return true;
          w.resolve();
          return false;
        });
      });
    return () => {
      cancelled = true;
    };
  }, [path, attempt]);

  const loading = Boolean(path) && !(settled && settled.path === path && settled.attempt === attempt);

  const reload = useCallback(
    () =>
      new Promise<void>((resolve) => {
        if (!path) {
          resolve();
          return;
        }
        waiters.current.push({ attempt, resolve });
        setAttempt((n) => n + 1);
      }),
    [path, attempt],
  );

  return { data, loading, error: loading ? null : error, reload, setData };
}

export function formatNumber(n: number | null | undefined, digits = 0): string {
  if (n === null || n === undefined || Number.isNaN(n)) return "—";
  return n.toLocaleString("en-MY", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
}

export function formatRM(n: number | null | undefined): string {
  if (n === null || n === undefined || Number.isNaN(n)) return "—";
  return `RM ${n.toLocaleString("en-MY", { maximumFractionDigits: 0 })}`;
}

/** Capitalise the first letter of a sentence that the API returns in lower case ("page 3" → "Page 3"). */
export function sentence(text: string): string {
  return text ? text.charAt(0).toUpperCase() + text.slice(1) : text;
}

/** The paragraphs a Word reference points at, counted the way a person counts them (from 1). The file counts from 0. */
export function paragraphNumbers(locator: Locator | null | undefined): number[] {
  if (locator?.paragraphs?.length) return locator.paragraphs.map((n) => n + 1);
  return locator?.paragraph != null ? [locator.paragraph + 1] : [];
}

/**
 * A source reference in words: "Page 3", "Sheet 'Machines', row 4 (A4:F4)", "Paragraph 7".
 * Says only what the locator actually records; never invents a position.
 */
export function describeSource(source: SourceRef | Locator | null | undefined, page?: number | null): string {
  if (!source) return page ? `Page ${page}` : "No page reference";
  const locator = "locator" in source ? (source.locator as Locator | null) : (source as Locator);
  const sheet = ("sheet" in source && source.sheet) || locator?.sheet;
  const row = ("row" in source && source.row) || locator?.row;
  const cells = locator?.cells ?? ("cells" in source ? source.cells : null);
  if (sheet) {
    if (row && cells) return `Sheet '${sheet}', row ${row} (${cells})`;
    if (row) return `Sheet '${sheet}', row ${row}`;
    return `Sheet '${sheet}'`;
  }
  if (locator?.kind === "docx") {
    // Word files have no fixed pages, so they are referenced by paragraph or table row.
    const numbers = paragraphNumbers(locator);
    if (numbers.length) return numbers.length === 1 ? `Paragraph ${numbers[0]}` : `Paragraphs ${numbers[0]}–${numbers[numbers.length - 1]}`;
    if (locator.table != null && locator.row != null) return `Table ${locator.table + 1}, row ${locator.row + 1}`;
    return "Word document";
  }
  const herePage = locator?.page ?? (("page" in source ? source.page : null) || page);
  if (locator?.table !== undefined && locator?.table !== null && locator?.row !== undefined && locator?.row !== null) {
    return `Page ${herePage ?? page ?? "—"}, table ${locator.table + 1}, row ${locator.row + 1}`;
  }
  return herePage ? `Page ${herePage}` : "No page reference";
}

/** The paragraph a Word reference points at, if it points at one. */
export function sourceParagraph(source: SourceRef | Locator | null | undefined): number | null {
  if (!source) return null;
  const locator = "locator" in source ? (source.locator as Locator | null) : (source as Locator);
  return locator?.paragraph ?? locator?.paragraphs?.[0] ?? null;
}

/** The same reference, short enough for a table cell. */
export function shortSource(source: SourceRef | Locator | null | undefined, page?: number | null): string {
  const text = describeSource(source, page);
  return text.replace(/^Page /, "p. ").replace(/^Sheet '/, "Sheet '");
}

/** Which page unit (worksheet) and row a reference points at, for opening a document at that spot. */
export function sourcePosition(source: SourceRef | Locator | null | undefined): { page: number | null; sheet: string | null; row: number | null } {
  if (!source) return { page: null, sheet: null, row: null };
  const locator = "locator" in source ? (source.locator as Locator | null) : (source as Locator);
  return {
    page: locator?.page ?? ("page" in source ? source.page : null) ?? null,
    sheet: ("sheet" in source && source.sheet) || locator?.sheet || null,
    row: ("row" in source && source.row) || locator?.row || null,
  };
}

/** An evidence record as a source reference, so it can be shown in words and opened where it sits in the file. */
export function toSourceRef(e: EvidenceRef & { document_id: number }): SourceRef {
  return {
    document_id: e.document_id,
    document_name: e.document_name ?? "Document",
    page: e.page ?? null,
    sheet: e.locator?.sheet ?? null,
    row: e.locator?.row ?? null,
    cells: e.locator?.cells ?? null,
    table: e.locator?.table ?? null,
    locator: e.locator ?? null,
    document_type: "evidence",
  };
}

/** Link that opens a document in the workspace at the place a reference points at. */
export function sourceHref(source: SourceRef): string {
  const pos = sourcePosition(source);
  const params = new URLSearchParams();
  if (source.document_type === "procurement") {
    params.set("tab", "tender");
    params.set("doc", String(source.document_id));
  } else {
    params.set("evdoc", String(source.document_id));
  }
  if (pos.page) params.set("page", String(pos.page));
  if (pos.row) params.set("row", String(pos.row));
  const para = sourceParagraph(source);
  if (para) params.set("para", String(para));
  return `/analysis?${params.toString()}`;
}
