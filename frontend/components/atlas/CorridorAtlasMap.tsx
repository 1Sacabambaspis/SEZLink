"use client";

import { cn } from "@/lib/utils";
import type { OpportunitySummary } from "@/lib/types";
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
} from "@/lib/corridor";

export const CORRIDOR_INK = {
  dark: {
    water: "#0b1522",
    contour: "rgba(255,255,255,0.055)",
    land: "#1b2d3f",
    coast: "#45657f",
    island: "#142637",
    islandCoast: "#3d5a74",
    route: "#5cb8ac",
    feeder: "rgba(143,169,192,0.5)",
    causeway: "#bfe0d9",
    label: "#f5f6f4",
    sub: "#9db0c1",
    waterLabel: "rgba(157,176,193,0.75)",
    count: "#8fc8bf",
    home: "#8fc8bf",
    node: "#dbe6ee",
    hub: "#2d8278",
  },
  light: {
    water: "#e2eaef",
    contour: "rgba(16,29,45,0.06)",
    land: "#f1efe8",
    coast: "#8fa3b3",
    island: "#e7e9e5",
    islandCoast: "#8fa3b3",
    route: "#24706a",
    feeder: "rgba(36,112,106,0.45)",
    causeway: "#1f625c",
    label: "#1c2b3a",
    sub: "#53657b",
    waterLabel: "rgba(83,101,123,0.8)",
    count: "#1f625c",
    home: "#24706a",
    node: "#1c2b3a",
    hub: "#2d8278",
  },
};

const GRATICULE = [105, 210, 315];

/**
 * The Johor–Singapore industrial corridor, with each district's opportunities on the map where the district is.
 * Selecting a district filters the list beside it; the same choice is a row of buttons below the map, so the map
 * is never the only way to reach it.
 */
export function districtFilters(opportunities: OpportunitySummary[], selected: string) {
  const counts: Record<string, number> = {};
  for (const o of opportunities) counts[o.location] = (counts[o.location] || 0) + 1;
  return [
    { key: "all", label: "All districts", count: opportunities.length },
    ...CORRIDOR_PLACES.filter((p) => (counts[p.key] || 0) > 0 || p.key === selected).map((p) => ({ key: p.key, label: p.label, count: counts[p.key] || 0 })),
  ];
}

export function CorridorAtlasMap({
  opportunities = [],
  selectedDistrict = "all",
  onSelectDistrict,
  homeDistrict = "senai",
  homeLabel = "Your business",
  theme = "dark",
  filters = true,
  className,
}: {
  opportunities?: OpportunitySummary[];
  selectedDistrict?: string;
  onSelectDistrict?: (district: string) => void;
  homeDistrict?: string;
  homeLabel?: string;
  theme?: "dark" | "light";
  /** The row of district buttons under the map. Off where the page offers the same choice beside it. */
  filters?: boolean;
  className?: string;
}) {
  const dark = theme === "dark";
  const c = CORRIDOR_INK[theme];
  const countByDistrict: Record<string, number> = {};
  for (const o of opportunities) countByDistrict[o.location] = (countByDistrict[o.location] || 0) + 1;
  const clickable = Boolean(onSelectDistrict);
  // Only the districts with opportunities on record are offered, after "all".
  const filterable = CORRIDOR_PLACES.filter((p) => (countByDistrict[p.key] || 0) > 0 || p.key === selectedDistrict);

  return (
    <div className={cn("flex min-w-0 flex-col overflow-hidden rounded-lg", dark ? "panel-dark text-paper" : "border border-line bg-surface text-ink", className)}>
      <div className={cn("flex flex-wrap items-center justify-between gap-x-4 gap-y-1 px-4 pt-3 pb-1")}>
        <p className={cn("text-sm font-semibold", dark ? "text-white" : "text-ink")}>Johor–Singapore industrial corridor</p>
        <ul className={cn("flex flex-wrap items-center gap-x-4 gap-y-1 text-xs", dark ? "text-on-dark-2" : "text-ink-2")}>
          <li className="inline-flex items-center gap-1.5">
            <span aria-hidden="true" className="inline-block size-2.5 rounded-full ring-2" style={{ backgroundColor: c.home, boxShadow: `0 0 0 2px ${dark ? "#0b1522" : "#e2eaef"}` }} />
            {homeLabel}
          </li>
          {/* Only said where it is true: the sign-in page shows the corridor without any opportunities on record */}
          {opportunities.length > 0 && (
            <li className="inline-flex items-center gap-1.5">
              <span aria-hidden="true" className="inline-block size-2.5 rounded-full" style={{ backgroundColor: c.hub }} />
              District with opportunities
            </li>
          )}
          {clickable && selectedDistrict !== "all" && (
            <li>
              <button
                type="button"
                onClick={() => onSelectDistrict?.("all")}
                className={cn("rounded-sm font-semibold underline underline-offset-2", dark ? "text-teal-200 hover:text-white" : "text-teal-700 hover:text-teal-800")}
              >
                Show all districts
              </button>
            </li>
          )}
        </ul>
      </div>

      <div className="scroll-thin overflow-x-auto">
      <svg viewBox="0 0 575 420" role="img" aria-label="Map of the Johor–Singapore industrial corridor: Johor districts, the strait, and Singapore, with the opportunities on record in each district" className="block h-auto w-full min-w-[575px]">
        <rect width="575" height="420" fill={c.water} />
        {/* Graticule and depth contours: the quiet structure of a chart */}
        {GRATICULE.map((g) => (
          <g key={g} stroke={c.contour} strokeWidth="1" aria-hidden="true">
            <line x1={g} y1="0" x2={g} y2="420" />
            <line x1="0" y1={g} x2="575" y2={g} />
          </g>
        ))}
        <g fill="none" stroke={c.contour} strokeWidth="1.2" aria-hidden="true">
          <path d="M6,384 Q120,350 232,382 T470,412" />
          <path d="M6,352 Q130,324 240,352 T470,376" />
          <path d="M492,34 Q530,110 512,200 T544,330" />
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
        {/* Flow along the corridor: goods moving one way, drawn as a repeating dash in motion */}
        <path d={CORRIDOR_ROUTE} fill="none" stroke={dark ? "#e6fbf6" : "#eff7f4"} strokeWidth="1.6" strokeLinejoin="round" strokeLinecap="round" pathLength={100} strokeDasharray="2 10" className="route-flow" aria-hidden="true" />
        <path d={CAUSEWAY} fill="none" stroke={c.causeway} strokeWidth="3" strokeLinecap="round" />
        <path d={SECOND_LINK} fill="none" stroke={c.causeway} strokeWidth="1.6" strokeLinecap="round" />
        <path d={SEA_LINK} fill="none" stroke={c.causeway} strokeWidth="1.4" strokeDasharray="4 4" />

        {/* Geographic names */}
        <g fontFamily="var(--font-mono)" aria-hidden="true">
          <text x="214" y="112" fontSize="15" letterSpacing="6" fill={c.sub} style={{ opacity: 0.75 }}>JOHOR</text>
          <text x="374" y="379" fontSize="12" letterSpacing="2.4" textAnchor="middle" fill={c.sub} style={{ opacity: 0.9 }}>SINGAPORE</text>
        </g>
        <g fontFamily="var(--font-sans)" fontStyle="italic" fontSize="12" fill={c.waterLabel} aria-hidden="true">
          <text x="44" y="300">Strait of Johor</text>
          <text x="568" y="250" textAnchor="end">South China Sea</text>
        </g>

        {/* Towns, for position */}
        <g fontFamily="var(--font-sans)" fontSize="12" fill={c.sub} aria-hidden="true">
          {CORRIDOR_TOWNS.map((t) => (
            <g key={t.label}>
              <circle cx={t.x} cy={t.y} r="2" fill={c.sub} />
              <text x={t.x + t.dx} y={t.y + t.dy} textAnchor={t.anchor}>{t.label}</text>
            </g>
          ))}
        </g>

        {/* Districts: each a real control when the map filters */}
        {CORRIDOR_PLACES.map((pt) => {
          const count = countByDistrict[pt.key] || 0;
          const isHome = pt.key === homeDistrict;
          const isSelected = selectedDistrict === pt.key;
          const pos = countPosition(pt);
          const label = `${pt.label}${count ? `, ${count} ${count === 1 ? "opportunity" : "opportunities"}` : ""}${clickable ? `. Filter by ${pt.label}.` : ""}`;
          const choose = () => {
            if (clickable && onSelectDistrict) onSelectDistrict(isSelected ? "all" : pt.key);
          };
          return (
            <g
              key={pt.key}
              role={clickable ? "button" : undefined}
              tabIndex={clickable ? 0 : undefined}
              aria-label={label}
              aria-pressed={clickable ? isSelected : undefined}
              onClick={choose}
              onKeyDown={(event) => {
                if (event.key === "Enter" || event.key === " ") {
                  event.preventDefault();
                  choose();
                }
              }}
              className={cn("outline-none transition-opacity [&_text]:transition-[fill] [&>circle]:transition-[fill]", clickable && "cursor-pointer hover:[&_text]:fill-(--hover) focus-visible:[&_circle]:stroke-(--hover)")}
              style={{ "--hover": dark ? "#8fc8bf" : "#1f625c" } as React.CSSProperties}
            >
              {/* A district beyond the frame is marked at the edge, with the route that leads to it. */}
              {pt.beyond === "north" && <path d={`M${pt.x - 4},${pt.y - 12} L${pt.x},${pt.y - 17} L${pt.x + 4},${pt.y - 12}`} fill="none" stroke={c.sub} strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" />}
              {(isSelected || isHome) && (
                <circle cx={pt.x} cy={pt.y} r={isSelected ? 15 : 12} fill="none" stroke={isHome ? c.home : c.route} strokeWidth="1.6" opacity={isSelected ? 1 : 0.7}>
                </circle>
              )}
              {count > 0 && <circle cx={pt.x} cy={pt.y} r={pt.corridor ? 11 : 8} fill={c.hub} opacity="0.28" />}
              <circle cx={pt.x} cy={pt.y} r={pt.corridor ? 6 : 4.5} fill={isHome ? c.home : count > 0 ? c.hub : c.node} stroke={dark ? "#0b1522" : "#ffffff"} strokeWidth="2" />
              <text x={pt.x + pt.dx} y={pt.y + pt.dy} textAnchor={pt.anchor} fontSize="13" fontWeight={pt.corridor || isHome ? 600 : 400} fill={c.label} fontFamily="var(--font-sans)">
                {pt.label}
              </text>
              {count > 0 && (
                <text x={pt.x + pos.dx} y={pt.y + pos.dy} textAnchor={pos.anchor} fontSize="12" fill={c.count} fontFamily="var(--font-mono)">
                  {count} {count === 1 ? "opportunity" : "opportunities"}
                </text>
              )}
            </g>
          );
        })}
      </svg>
      </div>

      {/* On a phone the map keeps the size of its names and scrolls sideways instead of shrinking */}
      <p className={cn("px-4 pt-2 text-xs md:hidden", dark ? "text-on-dark-3" : "text-ink-3")}>Swipe the map sideways to see the whole corridor.</p>

      {clickable && filters && (
        <div className={cn("flex flex-wrap items-center gap-2 border-t px-4 py-3", dark ? "border-white/10" : "border-line")}>
          <span className={cn("mr-1 text-xs", dark ? "text-on-dark-3" : "text-ink-3")}>Filter by district</span>
          {[
            { key: "all", label: "All districts", count: opportunities.length },
            ...filterable.map((p) => ({ key: p.key, label: p.label, count: countByDistrict[p.key] || 0 })),
          ].map((d) => {
            const on = selectedDistrict === d.key;
            return (
              <button
                key={d.key}
                type="button"
                aria-pressed={on}
                onClick={() => onSelectDistrict?.(d.key)}
                className={cn(
                  "inline-flex h-8 items-center gap-1.5 rounded-md border px-3 text-[13px] font-medium whitespace-nowrap transition-colors duration-150 focus-visible:ring-2 focus-visible:ring-teal-500/50",
                  on
                    ? dark
                      ? "border-teal-300 bg-teal-500 text-white"
                      : "border-teal-600 bg-teal-600 text-white"
                    : dark
                      ? "border-white/15 bg-white/[0.05] text-on-dark-2 hover:border-white/40 hover:text-white"
                      : "border-line-3 bg-surface text-ink-2 hover:border-ink-3 hover:text-ink",
                )}
              >
                {d.label}
                <span className={cn("tnum font-mono text-xs", on ? "text-white/85" : dark ? "text-on-dark-4" : "text-ink-4")}>{d.count}</span>
              </button>
            );
          })}
        </div>
      )}
    </div>
  );
}
