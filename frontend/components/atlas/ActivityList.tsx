"use client";

import type { ReactNode } from "react";
import { BookOpen, BookmarkCheck, Building2, CircleAlert, FileCheck2, FileScan, FileUp, History, SlidersHorizontal, UserRound } from "lucide-react";
import { cn } from "@/lib/utils";

export interface ActivityItem {
  id: number;
  action: string;
  /** The same action in words, and its recorded details in one line. Written by the service, not guessed here. */
  action_label?: string;
  summary?: string;
  actor_name?: string | null;
  actor_role?: string | null;
  sme_name?: string | null;
  entity_type: string | null;
  entity_id: string | null;
  detail: Record<string, unknown> | null;
  /** The server's own clock, without a time zone. */
  created_at: string | null;
}

export interface ActivityResponse {
  items: ActivityItem[];
}

/** Opening a session is not something a business did; the activity list leaves it out. */
export function isSessionEvent(item: Pick<ActivityItem, "action">): boolean {
  return item.action === "demo_login" || item.action === "login";
}

type Kind = "evidence" | "document" | "profile" | "plan" | "settings" | "failed" | "other";

function kindOf(action: string): Kind {
  if (action.endsWith("_failed")) return "failed";
  if (["confirm_passage", "link_evidence", "review_requirement", "evidence_search", "ask_document", "confirm_evidence"].includes(action)) return "evidence";
  if (["upload_document", "reprocess_document", "analyze_opportunity", "matching_analyze"].includes(action)) return "document";
  if (["consortium_save", "plan_saved", "consortium_plan"].includes(action)) return "plan";
  if (action === "update_rubric_weights" || action === "reseed") return "settings";
  if (/profile|indicator|capability|certification|machine/.test(action)) return "profile";
  return "other";
}

const KIND_STYLE: Record<Kind, { icon: typeof History; box: string; glyph: string }> = {
  evidence: { icon: FileCheck2, box: "bg-success-tint", glyph: "text-success" },
  document: { icon: FileUp, box: "bg-teal-50", glyph: "text-teal-700" },
  profile: { icon: UserRound, box: "bg-declared-tint", glyph: "text-declared" },
  plan: { icon: BookmarkCheck, box: "bg-teal-50", glyph: "text-teal-700" },
  settings: { icon: SlidersHorizontal, box: "bg-surface-2", glyph: "text-ink-2" },
  failed: { icon: CircleAlert, box: "bg-danger-tint", glyph: "text-danger" },
  other: { icon: FileScan, box: "bg-surface-2", glyph: "text-ink-2" },
};

const SETTINGS_ACTION_ICON: Record<string, typeof History> = {
  update_rubric_weights: SlidersHorizontal,
  upload_document: FileUp,
  reprocess_document: FileScan,
  analyze_opportunity: FileScan,
  matching_analyze: FileScan,
  consortium_save: BookmarkCheck,
  update_profile: Building2,
};

/** "11 Dec, 12:20" from the server's own clock. The timestamp has no time zone and up to six fraction digits, which some browsers refuse to parse. */
export function formatWhen(value: string | null | undefined): string {
  if (!value) return "time not recorded";
  const date = new Date(value.slice(0, 19));
  if (Number.isNaN(date.getTime())) return value.replace("T", " ").slice(0, 16);
  return new Intl.DateTimeFormat("en-MY", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }).format(date);
}

/** Who did it, in the words the record holds. */
function whoOf(item: ActivityItem): string {
  const role = item.actor_role ? { owner: "owner", admin: "administrator", viewer: "viewer" }[item.actor_role] ?? item.actor_role : null;
  if (item.actor_name) return role ? `${item.actor_name} (${role})` : item.actor_name;
  return role ? `The ${role}` : "";
}

/**
 * What was done in this workspace, most recent first, in words. With `technical`, each entry keeps the record it
 * was written from behind a disclosure, for whoever needs to audit it.
 */
export function ActivityList({
  items,
  technical = false,
  className,
  empty = "Nothing has been recorded yet.",
}: {
  items: ActivityItem[];
  technical?: boolean;
  className?: string;
  empty?: ReactNode;
}) {
  if (!items.length) {
    return (
      <div className={cn("border border-dashed border-line-3 rounded-lg px-5 py-8 text-center", className)}>
        <History className="mx-auto size-5 text-ink-4" aria-hidden="true" />
        <p className="mt-2 text-sm text-ink-3">{empty}</p>
      </div>
    );
  }
  return (
    <ol className={cn("divide-y divide-line", className)}>
      {items.map((item) => {
        const kind = kindOf(item.action);
        const Icon = (technical && SETTINGS_ACTION_ICON[item.action]) || KIND_STYLE[kind].icon;
        const who = whoOf(item);
        return (
          <li key={item.id} className="flex gap-3 py-3 first:pt-0 last:pb-0">
            <span aria-hidden="true" className={cn("mt-0.5 flex size-8 shrink-0 items-center justify-center rounded-md", KIND_STYLE[kind].box, KIND_STYLE[kind].glyph)}>
              <Icon className="size-4" />
            </span>
            <div className="min-w-0 flex-1">
              <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-0.5">
                <p className="text-sm font-medium text-ink">{item.action_label || item.action.replace(/_/g, " ")}</p>
                <time className="tnum font-mono text-xs text-ink-3" dateTime={item.created_at ?? undefined}>
                  {formatWhen(item.created_at)}
                </time>
              </div>
              <p className="mt-0.5 text-[13px] leading-relaxed text-ink-2">
                {item.summary}
                {who && <span className="text-ink-3"> — {who}</span>}
                {item.sme_name && <span className="text-ink-3">, {item.sme_name}</span>}
              </p>
              {technical && (
                <details className="group mt-1.5">
                  <summary className="inline-flex cursor-pointer list-none items-center gap-1 rounded-sm text-xs font-medium text-ink-3 outline-none transition-colors hover:text-teal-700 focus-visible:ring-2 focus-visible:ring-teal-500 [&::-webkit-details-marker]:hidden">
                    <BookOpen className="size-3.5" aria-hidden="true" />
                    Technical record
                  </summary>
                  <dl className="mt-2 grid gap-x-5 gap-y-1 rounded-md bg-surface-2 p-3 text-xs sm:grid-cols-[max-content_minmax(0,1fr)]">
                    <dt className="text-ink-3">Action code</dt>
                    <dd className="break-words font-mono text-ink-2">{item.action}</dd>
                    <dt className="text-ink-3">Record</dt>
                    <dd className="break-words font-mono text-ink-2">
                      {item.entity_type || "—"}
                      {item.entity_id ? ` #${item.entity_id}` : ""}
                    </dd>
                    <dt className="text-ink-3">Detail</dt>
                    <dd className="break-words font-mono whitespace-pre-wrap text-ink-2">{item.detail ? JSON.stringify(item.detail, null, 1) : "—"}</dd>
                  </dl>
                </details>
              )}
            </div>
          </li>
        );
      })}
    </ol>
  );
}
