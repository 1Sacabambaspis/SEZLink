"use client";

import { useMemo, useState } from "react";
import { ChevronRight } from "lucide-react";
import { cn } from "@/lib/utils";
import { formatNumber } from "@/lib/api";
import type { GraphEdge, GraphNode, GraphView } from "@/lib/types";
import { Methodology } from "./Methodology";

/**
 * A map of stored relationships, read left to right: your business, the buyer's requirements, what each requirement
 * takes, and the businesses that hold it. Every line is a record (a certificate, a capability, a review decision,
 * a rule in the tender). Nothing is placed here for display alone: the positions are computed from those records
 * each time the map is drawn, and the same relationships are listed in words underneath.
 */

const PAD = 16;
const GAP = 22;
const ITEM_GAP = 10;
const PARTNER_GAP = 14;
const GROUP_HEAD = 26;
const GROUP_GAP = 26;
const COLS = {
  lead: { x: 0, w: 152 },
  req: { x: 216, w: 258 },
  item: { x: 536, w: 178 },
  partner: { x: 768, w: 178 },
};
const WIDTH = COLS.partner.x + COLS.partner.w + PAD * 2;
const SPEC = {
  lead: { chars: 21, lines: 2, pad: 11, eyebrowH: 17, lineH: 18, subH: 19 },
  req: { chars: 32, lines: 3, pad: 9, eyebrowH: 17, lineH: 17, subH: 19 },
  item: { chars: 22, lines: 2, pad: 7, eyebrowH: 16, lineH: 16, subH: 0 },
  partner: { chars: 22, lines: 2, pad: 9, eyebrowH: 16, lineH: 16, subH: 19 },
};
type Col = keyof typeof COLS;

const INK = "#1c2b3a";
const INK_SOFT = "#41536a";
const MUTED = "#53657b";
const RULE = "#cfd7de";
const WATER = "#ddefea";
const WATER_LINE = "#b9e0d9";
const TEAL = "#24706a";
const AMBER = "#b07614";
const RED = "#b3261e";
const GREY = "#8ca0b3";

const TYPE_LABEL: Record<string, string> = {
  sme: "Business",
  requirement: "Buyer requirement",
  certification: "Certification",
  capability: "Capability",
  practice: "Working practice",
  constraint: "Capacity",
  document: "Document",
  opportunity: "Opportunity",
  criterion: "Readiness requirement",
  district: "District",
};

function wrap(text: string, maxChars: number, maxLines: number): string[] {
  const words = (text || "").replace(/\s+/g, " ").trim().split(" ").filter(Boolean);
  const lines: string[] = [];
  let line = "";
  for (const word of words) {
    if (!line) line = word;
    else if ((line + " " + word).length <= maxChars) line += " " + word;
    else {
      lines.push(line);
      line = word;
    }
  }
  if (line) lines.push(line);
  if (!lines.length) return [""];
  if (lines.length <= maxLines) return lines;
  const kept = lines.slice(0, maxLines);
  kept[maxLines - 1] = kept[maxLines - 1].replace(/\s+\S*$/, "") + "…";
  return kept;
}

interface Measured {
  lines: string[];
  eyebrow: string;
  sub: string;
  h: number;
}

interface Placed extends Measured {
  node: GraphNode;
  col: Col;
  x: number;
  y: number;
  w: number;
}

function leadStatus(view: GraphView, leadKey: string | null, key: string): GraphEdge | null {
  if (!leadKey) return null;
  return view.edges.find((e) => e.source === leadKey && e.target === key) ?? null;
}

function measure(node: GraphNode, col: Col): Measured {
  const spec = SPEC[col];
  const lines = wrap(node.label, spec.chars, spec.lines);
  let eyebrow = "";
  let sub = "";
  if (col === "lead") {
    eyebrow = "Your business";
    sub = node.district_name || node.district || "";
  } else if (col === "req") {
    eyebrow = [node.opportunity_code, node.level === "mandatory" ? "Mandatory" : node.level === "preferred" ? "Preferred" : node.level].filter(Boolean).join(" · ");
    sub = node.has_rule ? "Checked against your records" : "Needs a person's review";
  } else if (col === "item") {
    eyebrow = TYPE_LABEL[node.type] || node.type;
  } else if (col === "partner") {
    eyebrow = "Partner";
    sub = [node.district_name || node.district, node.capacity ? `${formatNumber(node.capacity)} ${node.capacity_unit || "units/month"}` : ""].filter(Boolean).join(" · ");
  }
  return { lines, eyebrow, sub, h: spec.pad * 2 + (eyebrow ? spec.eyebrowH : 0) + lines.length * spec.lineH + (sub ? spec.subH : 0) };
}

function layout(view: GraphView) {
  const byKey = new Map<string, GraphNode>(view.nodes.map((n) => [n.key, n]));
  const lead = view.nodes.find((n) => n.role === "lead") ?? view.nodes.find((n) => n.type === "sme") ?? null;
  const leadKey = lead?.key ?? null;
  const nodes = new Map<string, Placed>();
  const place = (node: GraphNode, col: Col, m: Measured, y: number) => {
    nodes.set(node.key, { ...m, node, col, x: PAD + COLS[col].x, y, w: COLS[col].w });
  };

  // Requirements in bands from top to bottom; what a requirement takes sits beside it.
  const reqItems = new Map<string, GraphNode[]>();
  for (const e of view.edges) {
    if (e.kind !== "requires") continue;
    const t = byKey.get(e.target);
    if (t) reqItems.set(e.source, [...(reqItems.get(e.source) ?? []), t]);
  }
  const groups = new Map<string, GraphNode[]>();
  for (const n of view.nodes) {
    if (n.type !== "requirement") continue;
    const g = n.opportunity_code ?? "";
    if (!groups.has(g)) groups.set(g, []);
    groups.get(g)!.push(n);
  }
  const multi = groups.size > 1;
  const groupHeads: Array<{ code: string; y: number }> = [];
  const placedItems = new Set<string>();
  const reqCentres: number[] = [];
  let y = PAD;
  for (const [code, reqs] of groups) {
    if (multi) {
      groupHeads.push({ code, y });
      y += GROUP_HEAD;
    }
    for (const req of reqs) {
      const m = measure(req, "req");
      const items = (reqItems.get(req.key) ?? []).filter((it) => !placedItems.has(it.key));
      const measured = items.map((it) => measure(it, "item"));
      const itemsH = measured.reduce((a, b) => a + b.h, 0) + ITEM_GAP * Math.max(0, items.length - 1);
      const band = Math.max(m.h, itemsH);
      place(req, "req", m, y + (band - m.h) / 2);
      let iy = y + (band - itemsH) / 2;
      items.forEach((it, i) => {
        place(it, "item", measured[i], iy);
        iy += measured[i].h + ITEM_GAP;
        placedItems.add(it.key);
      });
      reqCentres.push(y + band / 2);
      y += band + GAP;
    }
    if (multi) y += GROUP_GAP;
  }
  // A record with no requirement edge in view (it can happen only in an unscoped view).
  for (const n of view.nodes) {
    if (n.type === "requirement" || n.type === "sme" || nodes.has(n.key)) continue;
    const m = measure(n, "item");
    place(n, "item", m, y);
    y += m.h + ITEM_GAP;
  }

  if (lead) {
    const m = measure(lead, "lead");
    place(lead, "lead", m, Math.max(PAD, y / 2 - m.h / 2));
  }

  // Partners sit across from what they bring, then are eased apart so they never overlap.
  const partners = view.nodes.filter((n) => n.role === "partner");
  const measuredPartners = partners.map((p) => ({ p, m: measure(p, "partner") }));
  const centres = measuredPartners.map(({ p }) => {
    const targets = view.edges.filter((e) => e.source === p.key).map((e) => nodes.get(e.target)).filter((t): t is Placed => Boolean(t));
    if (!targets.length) return reqCentres[0] ?? PAD;
    return targets.reduce((a, t) => a + t.y + t.h / 2, 0) / targets.length;
  });
  const order = measuredPartners.map((_, i) => i).sort((a, b) => centres[a] - centres[b]);
  let cursor = PAD;
  for (const i of order) {
    const top = Math.max(centres[i] - measuredPartners[i].m.h / 2, cursor);
    place(measuredPartners[i].p, "partner", measuredPartners[i].m, top);
    cursor = top + measuredPartners[i].m.h + PARTNER_GAP;
  }

  // Where each line leaves and arrives, spread along the side of the box it touches.
  const sideTotal = new Map<string, number>();
  const sideSeen = new Map<string, number>();
  const sideKey = (key: string, dir: "out" | "in", otherX: number, selfX: number) => `${key}|${dir}|${otherX >= selfX ? "r" : "l"}`;
  for (const e of view.edges) {
    const s = nodes.get(e.source);
    const t = nodes.get(e.target);
    if (!s || !t) continue;
    const ks = sideKey(e.source, "out", t.x, s.x);
    const kt = sideKey(e.target, "in", s.x, t.x);
    sideTotal.set(ks, (sideTotal.get(ks) ?? 0) + 1);
    sideTotal.set(kt, (sideTotal.get(kt) ?? 0) + 1);
  }
  const points = view.edges.map((e) => {
    const s = nodes.get(e.source);
    const t = nodes.get(e.target);
    if (!s || !t) return null;
    const ks = sideKey(e.source, "out", t.x, s.x);
    const kt = sideKey(e.target, "in", s.x, t.x);
    const i = sideSeen.get(ks) ?? 0;
    const j = sideSeen.get(kt) ?? 0;
    sideSeen.set(ks, i + 1);
    sideSeen.set(kt, j + 1);
    const rightwards = t.x >= s.x;
    const sx = rightwards ? s.x + s.w : s.x;
    const ex = rightwards ? t.x : t.x + t.w;
    const sy = s.y + (s.h * (i + 1)) / ((sideTotal.get(ks) ?? 1) + 1);
    const ey = t.y + (t.h * (j + 1)) / ((sideTotal.get(kt) ?? 1) + 1);
    const bend = Math.max(30, Math.abs(ex - sx) * 0.45);
    const dx = rightwards ? bend : -bend;
    return { sx, sy, ex, ey, d: `M ${sx.toFixed(1)} ${sy.toFixed(1)} C ${(sx + dx).toFixed(1)} ${sy.toFixed(1)}, ${(ex - dx).toFixed(1)} ${ey.toFixed(1)}, ${ex.toFixed(1)} ${ey.toFixed(1)}` };
  });

  return { nodes, points, groupHeads, leadKey, height: Math.ceil(Math.max(y, cursor) + PAD) };
}

function lineStyle(e: GraphEdge): { stroke: string; width: number; dash?: string; marker: string } {
  if (e.kind === "meets") return { stroke: TEAL, width: 1.7, marker: "arrow-teal" };
  if (e.kind === "reviewed") return { stroke: TEAL, width: 1.7, dash: "2 3", marker: "arrow-teal" };
  if (e.kind === "lacks") {
    return /not met after review/i.test(e.label)
      ? { stroke: RED, width: 1.7, dash: "6 4", marker: "arrow-red" }
      : { stroke: AMBER, width: 1.7, dash: "6 4", marker: "arrow-amber" };
  }
  if (e.kind === "requires") return { stroke: GREY, width: 1.1, marker: "arrow-grey" };
  return { stroke: TEAL, width: 1.7, marker: "arrow-teal" };
}

function nameOf(key: string, byKey: Map<string, GraphNode>): string {
  const n = byKey.get(key);
  if (!n) return "a record";
  if (n.type === "requirement") return `“${(n.label || "").replace(/\s+/g, " ").slice(0, 110)}${(n.label || "").length > 110 ? "…" : ""}”`;
  if (n.type === "sme") return n.role === "lead" ? "Your business" : n.label;
  return n.label;
}

function sentenceFor(e: GraphEdge, byKey: Map<string, GraphNode>): string {
  const a = nameOf(e.source, byKey);
  const b = nameOf(e.target, byKey);
  switch (e.kind) {
    case "meets":
      return `${a} meets ${b} with evidence on file.`;
    case "reviewed":
      return `${a} meets ${b} after a person's review of the source.`;
    case "lacks":
      return /not met after review/i.test(e.label)
        ? `${a} was marked as not meeting ${b} after a person's review.`
        : `${a} has not shown evidence for ${b} yet.`;
    case "requires":
      return `${b} requires ${/one of/i.test(e.label) ? "one of: " : ""}${a}.`;
    default:
      return e.label === "meets with evidence" ? `${a} meets ${b} with evidence on file.` : `${a} ${e.label} ${b}${e.status ? ` (recorded as ${e.status})` : ""}.`;
  }
}

export function RelationshipMap({
  view,
  storageNote,
  className,
}: {
  view: GraphView;
  storageNote?: string | null;
  className?: string;
}) {
  const byKey = useMemo(() => new Map<string, GraphNode>(view.nodes.map((n) => [n.key, n])), [view]);
  const { nodes, points, groupHeads, leadKey, height } = useMemo(() => layout(view), [view]);
  const [selected, setSelected] = useState<string | null>(null);
  const active = selected && nodes.has(selected) ? selected : leadKey;
  const sentences = useMemo(() => view.edges.map((e) => sentenceFor(e, byKey)), [view, byKey]);

  const activeNode = active ? nodes.get(active) ?? null : null;
  const neighbours = useMemo(() => {
    const out = new Set<string>(active ? [active] : []);
    for (const e of view.edges) {
      if (e.source === active) out.add(e.target);
      if (e.target === active) out.add(e.source);
    }
    return out;
  }, [view, active]);
  const activeEdges = view.edges.map((e, i) => ({ e, i, sentence: sentences[i] })).filter(({ e }) => e.source === active || e.target === active);
  const status = activeNode && activeNode.node.type === "requirement" ? leadStatus(view, leadKey, activeNode.node.key) : null;
  const counts = view.counts;

  const leadEdges = leadKey ? view.edges.filter((e) => e.source === leadKey) : [];
  const activeFacts: Array<[string, string]> = [];
  if (activeNode) {
    const n = activeNode.node;
    if (n.type === "sme") {
      if (n.sector) activeFacts.push(["Sector", n.sector]);
      if (n.district_name || n.district) activeFacts.push(["District", n.district_name || n.district || ""]);
      if (n.capacity) activeFacts.push(["Monthly capacity", `${formatNumber(n.capacity)} ${n.capacity_unit || "units/month"}`]);
      if (n.role === "lead") {
        const meets = leadEdges.filter((e) => e.kind === "meets" || e.kind === "reviewed").length;
        const lacks = leadEdges.filter((e) => e.kind === "lacks").length;
        activeFacts.push(["Buyer requirements", `${meets} met with evidence · ${lacks} not yet evidenced`]);
      } else {
        const closes = view.edges.filter((e) => e.source === n.key);
        activeFacts.push(["Brings", closes.length ? `${closes.length} ${closes.length === 1 ? "record or requirement" : "records and requirements"} you do not have` : "No record shown on this map"]);
      }
    } else if (n.type === "requirement") {
      if (n.opportunity_code) activeFacts.push(["Tender", n.opportunity_code]);
      activeFacts.push(["Level", n.level === "mandatory" ? "Mandatory" : n.level === "preferred" ? "Preferred" : n.level || "—"]);
      activeFacts.push(["How it is checked", n.has_rule ? "Against your business records, automatically" : "By a person, reading the source"]);
      if (n.page) activeFacts.push(["Where it is written", `Page ${n.page} of the tender`]);
      if (status) {
        activeFacts.push([
          "Your business",
          status.kind === "meets" ? "Meets it with evidence on file" : status.kind === "reviewed" ? "Meets it after a person's review" : /not met after review/i.test(status.label) ? "Marked as not meeting it after a person's review" : "Not yet evidenced",
        ]);
      }
      const closers = view.edges.filter((e) => e.kind === "closes" && e.label === "meets with evidence" && e.target === n.key).map((e) => nameOf(e.source, byKey));
      const takers = view.edges.filter((e) => e.kind === "requires" && e.source === n.key).map((e) => nameOf(e.target, byKey));
      activeFacts.push(["What it takes", takers.length ? takers.join("; ") : "Stated in the requirement itself"]);
      activeFacts.push(["Businesses that meet it", closers.length ? closers.join(", ") : "None on this map"]);
    }
  }

  // The card clips its corners with `overflow: clip`, which is not a scroll container (unlike `hidden`), so the
  // reading panel can stay in view while the page scrolls past the map.
  return (
    <section className={cn("overflow-clip rounded-lg border border-line bg-surface", className)} aria-label="Relationship map" data-testid="relationship-map">
      <header className="flex flex-wrap items-baseline justify-between gap-x-6 gap-y-1 border-b border-line px-5 py-3.5">
        <h3 className="font-display text-base font-semibold text-ink">How your business, the requirements and other businesses connect</h3>
        <p className="tnum text-xs text-ink-3">
          Showing {counts.nodes_shown} of {counts.nodes_total} records · {counts.edges_shown} of {counts.edges_total} relationships
        </p>
      </header>

      {/* On a phone the picture would be too small to read: the boxes are a list of buttons instead, with the same reading. */}
      <div className="border-b border-line p-4 xl:hidden">
        <p className="mb-2 text-[13px] font-medium text-ink-2">Select a box to read what it connects to</p>
        <div className="scroll-thin max-h-[300px] space-y-1.5 overflow-y-auto" role="group" aria-label="Boxes on the map">
          {[...nodes.values()].map((n) => (
            <button
              key={n.node.key}
              type="button"
              aria-pressed={n.node.key === active}
              onClick={() => setSelected(n.node.key)}
              className={cn("block w-full rounded-md border px-3 py-2 text-left outline-none transition-colors duration-150 focus-visible:ring-2 focus-visible:ring-teal-500/50", n.node.key === active ? "border-teal-500 bg-teal-50" : "border-line hover:bg-canvas")}
            >
              <span className="block font-mono text-xs text-ink-3">{TYPE_LABEL[n.node.type] || n.node.type}</span>
              <span className="block text-sm font-semibold leading-snug text-ink">{n.node.label}</span>
            </button>
          ))}
        </div>
      </div>

      {/* One column that may shrink below the map's width, so the map scrolls inside itself on narrow screens. */}
      <div className="hidden grid-cols-1 gap-px bg-line xl:grid xl:grid-cols-[minmax(0,1fr)_minmax(280px,320px)] xl:items-start">
        <div className="min-w-0 bg-surface">
          <div className="scroll-thin overflow-x-auto" tabIndex={0} role="region" aria-label="Relationship map. Select a box to read what it connects to.">
            <svg
              viewBox={`0 0 ${WIDTH} ${Math.max(height, 260)}`}
              className="block h-auto w-full min-w-[1060px]"
              role="img"
              aria-label={`Map of ${counts.edges_shown} stored relationships between your business, ${view.nodes.filter((n) => n.type === "requirement").length} buyer requirements and ${view.nodes.filter((n) => n.role === "partner").length} partner businesses. The same relationships are listed in words below the map.`}
            >
              <defs>
                {[
                  ["arrow-teal", TEAL],
                  ["arrow-amber", AMBER],
                  ["arrow-red", RED],
                  ["arrow-grey", GREY],
                ].map(([id, color]) => (
                  <marker key={id} id={id} viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
                    <path d="M0,0.8 L7.4,4 L0,7.2 Z" fill={color} />
                  </marker>
                ))}
              </defs>

              {groupHeads.map((g) => (
                <text key={g.code} x={PAD} y={g.y + 13} fontFamily="var(--font-mono)" fontSize="12" fontWeight="600" letterSpacing="0.06em" fill={MUTED}>
                  {g.code || "Requirements"}
                </text>
              ))}

              {view.edges.map((e, i) => {
                const p = points[i];
                if (!p) return null;
                const style = lineStyle(e);
                const lit = Boolean(active) && (e.source === active || e.target === active);
                return (
                  <path
                    key={`${e.source}-${e.target}-${e.relation}-${i}`}
                    d={p.d}
                    fill="none"
                    stroke={style.stroke}
                    strokeWidth={lit ? style.width + 0.6 : style.width}
                    strokeDasharray={style.dash}
                    strokeOpacity={active && !lit ? 0.18 : 0.95}
                    markerEnd={`url(#${style.marker})`}
                    opacity={active && !lit ? 0.5 : 1}
                    style={{ transition: "stroke-opacity 160ms ease-out, opacity 160ms ease-out" }}
                  />
                );
              })}

              {[...nodes.values()].map((n) => {
                const node = n.node;
                const isActive = node.key === active;
                const dim = Boolean(active) && !neighbours.has(node.key);
                const spec = SPEC[n.col];
                const leadEdge = node.type === "requirement" ? leadStatus(view, leadKey, node.key) : null;
                const accent =
                  n.col === "lead"
                    ? null
                    : n.col === "req"
                      ? !leadEdge
                        ? RULE
                        : leadEdge.kind === "meets"
                          ? TEAL
                          : leadEdge.kind === "reviewed"
                            ? TEAL
                            : /not met after review/i.test(leadEdge.label)
                              ? RED
                              : AMBER
                      : null;
                const fill = n.col === "lead" ? "#1f625c" : n.col === "partner" ? WATER : n.col === "item" ? "#eef1f1" : "#ffffff";
                const stroke = isActive ? "#2d8278" : n.col === "partner" ? TEAL : RULE;
                const titleFill = n.col === "lead" ? "#ffffff" : n.col === "req" || n.col === "partner" ? INK : INK_SOFT;
                const textX = n.x + (n.col === "req" ? 14 : 10);
                const eyebrowY = n.y + spec.pad + 10;
                const textY = n.y + spec.pad + (n.eyebrow ? spec.eyebrowH : 0) + spec.lineH * 0.78;
                const subY = textY + n.lines.length * spec.lineH + (spec.subH || 0) * 0.72;
                return (
                  <g
                    key={node.key}
                    role="button"
                    tabIndex={0}
                    aria-pressed={isActive}
                    aria-label={`${TYPE_LABEL[node.type] || node.type}: ${node.label}`}
                    onClick={() => setSelected(node.key)}
                    onKeyDown={(ev) => {
                      if (ev.key === "Enter" || ev.key === " ") {
                        ev.preventDefault();
                        setSelected(node.key);
                      }
                    }}
                    className="cursor-pointer outline-none focus-visible:stroke-[#2d8278]"
                    opacity={dim ? 0.32 : 1}
                    style={{ transition: "opacity 160ms ease-out" }}
                    data-node={node.key}
                  >
                    <rect x={n.x} y={n.y} width={n.w} height={n.h} fill={fill} stroke={stroke} strokeWidth={isActive ? 2 : 1} rx={6} />
                    {accent && <rect x={n.x} y={n.y} width={4} height={n.h} rx={2} fill={accent} />}
                    {n.eyebrow && (
                      <text x={textX} y={eyebrowY} fontFamily="var(--font-mono)" fontSize="12" fontWeight="600" letterSpacing="0.05em" fill={n.col === "lead" ? WATER_LINE : MUTED}>
                        {n.eyebrow.toUpperCase()}
                      </text>
                    )}
                    <text x={textX} y={textY} fontFamily="var(--font-sans)" fontSize={n.col === "req" ? 13.5 : 13} fontWeight={n.col === "item" ? 500 : 600} fill={titleFill}>
                      {n.lines.map((line, li) => (
                        <tspan key={li} x={textX} dy={li === 0 ? 0 : spec.lineH}>
                          {line}
                        </tspan>
                      ))}
                    </text>
                    {n.sub && (
                      <text x={textX} y={subY} fontFamily="var(--font-sans)" fontSize="12" fill={n.col === "lead" ? WATER_LINE : MUTED}>
                        {n.sub}
                      </text>
                    )}
                  </g>
                );
              })}
            </svg>
          </div>

          <ul className="flex flex-wrap gap-x-5 gap-y-1.5 border-t border-line px-5 py-3 text-xs text-ink-2">
            {[
              [TEAL, undefined, "Met with evidence"],
              [TEAL, "2 3", "Met after a person's review"],
              [AMBER, "6 4", "Not yet evidenced"],
              [RED, "6 4", "Marked not met after review"],
              [GREY, undefined, "Requires"],
            ].map(([color, dash, label]) => (
              <li key={label as string} className="inline-flex items-center gap-2">
                <svg width="26" height="8" aria-hidden="true">
                  <line x1="0" y1="4" x2="22" y2="4" stroke={color as string} strokeWidth="1.8" strokeDasharray={dash as string | undefined} />
                  <path d="M22,0.8 L26,4 L22,7.2 Z" fill={color as string} />
                </svg>
                {label as string}
              </li>
            ))}
          </ul>
        </div>

        {/* What the selected box is, and every relationship it has, in words. The panel stays in view while the map
            scrolls, and the column behind it keeps the panel's own colour, so only the panel appears to move. */}
        <div className="bg-canvas xl:self-stretch">
          <aside className="scroll-thin p-4 text-[13px] xl:sticky xl:top-[calc(var(--topbar-h)+1.25rem)] xl:max-h-[calc(100vh-var(--topbar-h)-2.5rem)] xl:overflow-y-auto" aria-live="polite" data-testid="map-reading">
            {activeNode ? (
              <div className="space-y-3.5">
                <div>
                  <p className="font-mono text-xs text-ink-3">{TYPE_LABEL[activeNode.node.type] || activeNode.node.type}</p>
                  <h4 className="mt-0.5 font-display text-base font-semibold leading-snug text-ink">{activeNode.node.label}</h4>
                </div>
                {activeFacts.length > 0 && (
                  <dl className="space-y-1.5">
                    {activeFacts.map(([k, v]) => (
                      <div key={k} className="grid grid-cols-[minmax(0,0.8fr)_minmax(0,1.2fr)] gap-x-3">
                        <dt className="font-mono text-xs leading-5 text-ink-3">{k}</dt>
                        <dd className="leading-snug text-ink">{v}</dd>
                      </div>
                    ))}
                  </dl>
                )}
                <div>
                  <p className="text-xs font-semibold text-ink-2">{activeEdges.length ? `${activeEdges.length} relationship${activeEdges.length === 1 ? "" : "s"}` : "No relationship on this map"}</p>
                  <ul className="mt-2 space-y-2">
                    {activeEdges.map(({ e, sentence }) => (
                      <li key={`${e.source}-${e.target}-${e.relation}`} className="flex gap-2.5 leading-relaxed text-ink-2">
                        <span aria-hidden="true" className="mt-[0.45rem] inline-block size-2 shrink-0 rounded-full" style={{ backgroundColor: lineStyle(e).stroke }} />
                        <span>{sentence}</span>
                        {e.document && <span className="mt-0.5 block font-mono text-xs text-ink-3">Record: {e.document}</span>}
                      </li>
                    ))}
                  </ul>
                </div>
              </div>
            ) : (
              <p className="leading-relaxed text-ink-2">Select a box on the map to read what it connects to.</p>
            )}
          </aside>
        </div>
      </div>

      <details className="group">
        <summary className="flex cursor-pointer list-none items-center gap-2 rounded-b-lg px-5 py-3 text-sm font-medium text-ink-2 transition-colors duration-150 hover:text-teal-700 [&::-webkit-details-marker]:hidden">
          <ChevronRight className="size-4 shrink-0 text-ink-3 transition-transform duration-200 group-open:rotate-90" aria-hidden="true" />
          <span className="group-open:hidden">Read every relationship as a list ({sentences.length})</span>
          <span className="hidden group-open:inline">Hide the list</span>
        </summary>
        <ul className="scroll-thin max-h-[360px] space-y-2 overflow-y-auto border-t border-line px-5 py-4 text-[13px] leading-relaxed text-ink-2">
          {sentences.map((s, i) => (
            <li key={i} className="flex gap-2.5">
              <span aria-hidden="true" className="mt-[0.45rem] inline-block size-2 shrink-0 rounded-full" style={{ backgroundColor: lineStyle(view.edges[i]).stroke }} />
              <span>{s}</span>
            </li>
          ))}
        </ul>
      </details>

      <Methodology
        title="How this map is built"
        className="rounded-b-lg rounded-t-none border-0 border-t border-line"
        summary="Every line is a stored record: a certificate or capability held by a business with its verification status, a decision a business owner made after reading a requirement, or a rule written in the tender. The map is drawn from those records each time it is opened."
      >
        <ul className="list-disc space-y-1 pl-4">
          <li>{storageNote || "The relationships are held in the same database as the rest of SEZLink and read as a graph when needed; there is no separate copy kept just for drawing."}</li>
          <li>A requirement counts as met only where a business holds a record that meets it with evidence on file, or where its owner confirmed it after reading the source. Anything else is drawn as not yet evidenced.</li>
          <li>
            Showing {counts.nodes_shown} of {counts.nodes_total} records and {counts.edges_shown} of {counts.edges_total} relationships. Partner businesses are those that bring something your business does not have.
          </li>
          {!view.edges.some((e) => e.document) && <li>Other businesses&apos; documents stay private to them: the map shows that a record exists, never the document itself.</li>}
        </ul>
      </Methodology>
    </section>
  );
}
