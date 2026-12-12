"use client";

import { useState } from "react";
import { cn } from "@/lib/utils";
import type { OpportunitySummary } from "@/lib/types";
import { CORRIDOR_INK } from "@/components/atlas/CorridorAtlasMap";
import {
  CAUSEWAY,
  CORRIDOR_PLACES,
  CORRIDOR_ROUTE,
  CORRIDOR_TOWNS,
  FEEDER_ROUTES,
  JOHOR_PATH,
  SEA_LINK,
  SECOND_LINK,
  SINGAPORE_PATH,
  countPosition,
  johorCoast,
  placeAt,
} from "@/lib/corridor";

/** The corridor in its own frame (lib/corridor.ts), with open sea added to the east so its coast has room around it. */
const VIEW = { x: 0, y: 56, w: 700, h: 350 };

/**
 * The control points of each link from your business, so the links leave your business clear of its own name, do not
 * lie on one another, and do not run across a place name.
 */
const BOW: Record<string, string> = {
  johor_bahru: "Q320,298",
  pasir_gudang: "Q375,275",
  pengerang: "Q388,340",
  kluang: "Q290,170",
  batu_pahat: "C300,215 150,265",
};

const GRATICULE_X = [105, 210, 315, 420, 525, 630];

/** The figures of the tender whose link is traced on the map. */
function TicketCard({ opportunity, home }: { opportunity: OpportunitySummary; home: string }) {
  const match = opportunity.match;
  const sameDistrict = opportunity.location === home;
  return (
    <div className="m-pop grid gap-x-8 gap-y-3 rounded-lg bg-white/[0.06] p-3.5 sm:grid-cols-[minmax(0,1fr)_auto] sm:items-center" aria-live="polite">
      <div className="min-w-0">
        <div className="flex items-center gap-2">
          <span className="font-mono text-xs font-semibold tracking-[0.04em] text-teal-300">{opportunity.code}</span>
          <span className="text-xs text-on-dark-3">Tender</span>
        </div>
        <p className="mt-1 text-sm leading-snug font-semibold text-white">{opportunity.title}</p>
        <p className="mt-1 text-xs text-on-dark-3">
          {opportunity.district_name} · {opportunity.industry}
        </p>
      </div>
      <dl className="grid grid-cols-2 gap-x-6 border-t border-white/10 pt-3 sm:border-t-0 sm:border-l sm:pt-0 sm:pr-2 sm:pl-6">
        <div>
          <dt className="text-xs text-on-dark-3">Match</dt>
          <dd className="tnum font-display text-2xl font-semibold text-white">{Math.round(match?.fit ?? 0)}%</dd>
        </div>
        <div>
          <dt className="text-xs text-on-dark-3">Mandatory met</dt>
          <dd className="tnum font-display text-2xl font-semibold text-white">
            {match?.mandatory_met ?? 0} <span className="text-sm font-normal text-on-dark-3">of {match?.mandatory_total ?? 0}</span>
          </dd>
        </div>
      </dl>
      <p className="text-xs text-teal-200 sm:col-span-2">{sameDistrict ? "In your own district" : `Linked from your business in ${placeAt(home)?.label ?? home}`}</p>
    </div>
  );
}

/**
 * How a business connects with opportunities: your business on the corridor, a link to every district that holds a
 * tender, and the tender's own figures. Choosing a tender in the list highlights its link and district.
 */
export function CorridorLinks({ opportunities = [], homeDistrict = "senai", className }: { opportunities?: OpportunitySummary[]; homeDistrict?: string; className?: string }) {
  const [chosenId, setChosenId] = useState<number | null>(null);
  const c = CORRIDOR_INK.dark;

  const tenders = [...opportunities].sort((a, b) => (b.match?.fit ?? 0) - (a.match?.fit ?? 0));
  // Until one is chosen, the tender traced is the best match outside your own district, so a link is drawn from the start.
  const active = tenders.find((o) => o.id === chosenId) ?? tenders.find((o) => o.location !== homeDistrict) ?? tenders[0];
  const countByDistrict: Record<string, number> = {};
  for (const o of tenders) countByDistrict[o.location] = (countByDistrict[o.location] || 0) + 1;

  const home = placeAt(homeDistrict) ?? placeAt("senai");
  const hx = home?.x ?? 0;
  const hy = home?.y ?? 0;

  return (
    <div className={cn("overflow-hidden rounded-xl bg-navy-950 text-paper shadow-[0_0_0_1px_rgba(255,255,255,0.14),var(--shadow-pop)]", className)}>
      <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1 border-b border-white/10 px-4 py-2.5">
        <p className="text-sm font-semibold text-white">Johor–Singapore industrial corridor</p>
        <p className="text-xs text-on-dark-3">Synthetic demonstration data</p>
      </div>

      <div className="scroll-thin overflow-x-auto">
        <div className="min-w-[640px]">
          <svg viewBox={`${VIEW.x} ${VIEW.y} ${VIEW.w} ${VIEW.h}`} role="img" aria-label="Map of the Johor–Singapore industrial corridor. A business in Senai is linked to each district that holds a demonstration tender." className="block h-auto w-full">
            <rect x={VIEW.x} y={VIEW.y} width={VIEW.w} height={VIEW.h} fill={c.water} />
            {/* Graticule and depth contours: the quiet structure of a chart */}
            <g stroke={c.contour} strokeWidth="1" aria-hidden="true">
              {GRATICULE_X.map((g) => (
                <line key={`x${g}`} x1={g} y1={VIEW.y} x2={g} y2={VIEW.y + VIEW.h} />
              ))}
              {[105, 210, 315].map((g) => (
                <line key={`y${g}`} x1={VIEW.x} y1={g} x2={VIEW.x + VIEW.w} y2={g} />
              ))}
            </g>
            <g fill="none" stroke={c.contour} strokeWidth="1.2" aria-hidden="true">
              <path d="M6,384 Q120,350 232,382 T470,412" />
              <path d="M6,352 Q130,324 240,352 T470,376" />
              <path d="M492,34 Q530,110 512,200 T544,330" />
              <path d="M560,70 Q610,160 596,260 T640,380" />
              <path d="M618,60 Q668,150 654,250 T690,370" />
            </g>

            {/* Land; the shoreline is drawn apart so that it can give way behind a name */}
            <path d={JOHOR_PATH} fill={c.land} />
            <path d={johorCoast(countByDistrict)} fill="none" stroke={c.coast} strokeWidth="1.4" />
            <path d={SINGAPORE_PATH} fill={c.island} stroke={c.islandCoast} strokeWidth="1.2" />

            {/* Routes: suppliers feeding the corridor, the corridor itself, and the crossings to Singapore */}
            {FEEDER_ROUTES.map((d) => (
              <path key={d} d={d} fill="none" stroke={c.feeder} strokeWidth="1.4" strokeDasharray="4 4" strokeLinejoin="round" />
            ))}
            <path d={CORRIDOR_ROUTE} fill="none" stroke={c.route} strokeWidth="2.6" strokeLinejoin="round" strokeLinecap="round" />
            <path d={CORRIDOR_ROUTE} fill="none" stroke="#e6fbf6" strokeWidth="1.6" strokeLinejoin="round" strokeLinecap="round" pathLength={100} strokeDasharray="2 10" className="route-flow" aria-hidden="true" />
            <path d={CAUSEWAY} fill="none" stroke={c.causeway} strokeWidth="3" strokeLinecap="round" />
            <path d={SECOND_LINK} fill="none" stroke={c.causeway} strokeWidth="1.6" strokeLinecap="round" />
            <path d={SEA_LINK} fill="none" stroke={c.causeway} strokeWidth="1.4" strokeDasharray="4 4" />

            {/* Geographic names. The plate is drawn as narrow as 640px, so nothing in it is set below 13.5 units. */}
            <g fontFamily="var(--font-mono)" aria-hidden="true">
              <text x="214" y="112" fontSize="15" letterSpacing="6" fill={c.sub} style={{ opacity: 0.75 }}>JOHOR</text>
              <text x="374" y="379" fontSize="13.5" letterSpacing="2.4" textAnchor="middle" fill={c.sub} style={{ opacity: 0.9 }}>SINGAPORE</text>
            </g>
            <g fontFamily="var(--font-sans)" fontStyle="italic" fontSize="13.5" fill={c.waterLabel} aria-hidden="true">
              <text x="44" y="300">Strait of Johor</text>
              <text x="690" y="252" textAnchor="end">South China Sea</text>
            </g>

            {/* Towns, for position */}
            <g fontFamily="var(--font-sans)" fontSize="13.5" fill={c.sub} aria-hidden="true">
              {CORRIDOR_TOWNS.filter((t) => t.label !== "Kulai").map((t) => (
                <g key={t.label}>
                  <circle cx={t.x} cy={t.y} r="2" fill={c.sub} />
                  <text x={t.x + t.dx} y={t.y + t.dy} textAnchor={t.anchor}>{t.label}</text>
                </g>
              ))}
            </g>

            {/* One link from your business to each district that holds a tender */}
            {CORRIDOR_PLACES.filter((pt) => (countByDistrict[pt.key] || 0) > 0 && pt.key !== homeDistrict).map((pt, i) => {
              const on = active?.location === pt.key;
              const d = `M${hx},${hy} ${BOW[pt.key] ?? `Q${(hx + pt.x) / 2},${(hy + pt.y) / 2}`} ${pt.x},${pt.y}`;
              return (
                <g key={pt.key}>
                  <path d={d} fill="none" stroke={on ? c.route : "rgba(159,186,209,0.62)"} strokeWidth={on ? 2.2 : 1.5} strokeLinecap="round" pathLength={100} className="link-draw" style={{ animationDelay: `${260 + i * 90}ms` }} />
                  {on && <path d={d} fill="none" stroke="#e6fbf6" strokeWidth="1.5" strokeLinecap="round" pathLength={100} strokeDasharray="2 10" className="route-flow" aria-hidden="true" />}
                </g>
              );
            })}

            {/* Districts: your business, and each district with its tenders */}
            {CORRIDOR_PLACES.filter((pt) => !pt.beyond).map((pt) => {
              const count = countByDistrict[pt.key] || 0;
              const isHome = pt.key === homeDistrict;
              const on = Boolean(active) && active?.location === pt.key;
              const pos = countPosition(pt);
              return (
                <g key={pt.key} aria-hidden="true">
                  {on && <circle cx={pt.x} cy={pt.y} r="9" fill="none" stroke={c.route} strokeWidth="1.6" className="node-ping" />}
                  {(on || isHome) && <circle cx={pt.x} cy={pt.y} r={on ? 14 : 11} fill="none" stroke={isHome ? c.home : c.route} strokeWidth="1.6" opacity={on ? 1 : 0.7} />}
                  {count > 0 && <circle cx={pt.x} cy={pt.y} r={pt.corridor ? 11 : 8} fill={c.hub} opacity="0.28" />}
                  <circle cx={pt.x} cy={pt.y} r={pt.corridor || isHome ? 6 : 4.5} fill={isHome ? c.home : count > 0 ? c.hub : c.node} stroke={c.water} strokeWidth="2" />
                  <text x={pt.x + pt.dx} y={pt.y + pt.dy} textAnchor={pt.anchor} fontSize="14" fontWeight={pt.corridor || isHome ? 600 : 400} fill={c.label} fontFamily="var(--font-sans)">
                    {pt.label}
                  </text>
                  {count > 0 && (
                    <text x={pt.x + pos.dx} y={pt.y + pos.dy + (pos.above ? -3 : 2)} textAnchor={pos.anchor} fontSize="13.5" fill={c.count} fontFamily="var(--font-mono)">
                      {count} {count === 1 ? "tender" : "tenders"}
                    </text>
                  )}
                </g>
              );
            })}
          </svg>
        </div>
      </div>
      <p className="px-4 pt-2 text-xs text-on-dark-3 md:hidden">Swipe the map sideways to see the whole corridor.</p>

      <div className="border-t border-white/10 px-4 py-3">
        {/* The figures sit under the map, so nothing on the map is covered at any width */}
        {active && <TicketCard key={active.id} opportunity={active} home={homeDistrict} />}

        <div className="mt-3 flex flex-wrap items-center justify-between gap-x-4 gap-y-1">
          <p className="text-xs text-on-dark-3">Choose a tender to trace its link from your business</p>
          <ul className="flex items-center gap-x-4 gap-y-1 text-xs text-on-dark-2">
            <li className="inline-flex items-center gap-1.5">
              <span aria-hidden="true" className="inline-block size-2.5 rounded-full" style={{ backgroundColor: c.home, boxShadow: "0 0 0 2.5px rgba(143, 200, 191, 0.35)" }} />
              Your business
            </li>
            <li className="inline-flex items-center gap-1.5">
              <span aria-hidden="true" className="inline-block size-2.5 rounded-full" style={{ backgroundColor: c.hub }} />
              District with tenders
            </li>
          </ul>
        </div>
        <div role="group" aria-label="Tenders on the corridor" className="mt-2.5 grid grid-cols-2 gap-2 sm:grid-cols-3">
          {tenders.map((o) => {
            const on = o.id === active?.id;
            return (
              <button
                key={o.id}
                type="button"
                aria-pressed={on}
                onClick={() => setChosenId(o.id)}
                className={cn(
                  "flex min-w-0 flex-col items-start rounded-md border px-3 py-2 text-left transition-colors duration-150 focus-visible:ring-2 focus-visible:ring-teal-400/70 focus-visible:outline-none",
                  on ? "border-teal-300 bg-teal-500 text-white" : "border-white/15 bg-white/[0.05] text-paper hover:border-white/40",
                )}
              >
                <span className="flex w-full items-baseline justify-between gap-2">
                  <span className="font-mono text-xs">{o.code}</span>
                  <span className={cn("tnum text-[13px] font-semibold", on ? "text-white" : "text-teal-200")}>{Math.round(o.match?.fit ?? 0)}%</span>
                </span>
                <span className={cn("mt-0.5 w-full truncate text-xs", on ? "text-white/85" : "text-on-dark-3")}>{o.district_name}</span>
              </button>
            );
          })}
        </div>
      </div>
    </div>
  );
}
