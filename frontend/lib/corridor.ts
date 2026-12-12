/**
 * The Johor–Singapore industrial corridor, drawn as an original schematic from the real positions of its places.
 * Coordinates are an equirectangular projection of longitude and latitude onto a 575 × 420 frame
 * (x = (lon − 102.80) × 360, y = (2.36 − lat) × 360), so districts keep their true bearing and distance from
 * each other and from the strait. The frame takes in the south of Johor, where the corridor runs, and Singapore.
 * Shared by the opportunity map and the landing page's corridor illustration.
 */

export interface CorridorPlace {
  key: string;
  label: string;
  x: number;
  y: number;
  /** Where the name sits relative to the point. */
  anchor: "start" | "end" | "middle";
  dx: number;
  dy: number;
  /** A district the platform holds opportunities for, and a stop on the corridor. */
  corridor: boolean;
  /** The place lies beyond the frame (further north); it is marked at the edge with the way to it. */
  beyond?: "north";
}

/** Johor mainland: down the east coast, round the south-eastern tip, west along the strait, up the west coast. */
export const JOHOR_PATH =
  "M0,0 H575 V34 L520,64 L492,119 L462,176 L440,232 L436,270 L470,319 L498,354 L500,366 L478,372 L452,362 L436,346 L422,322 L400,328 L378,332 L362,338 L345,318 L330,324 L312,333 L290,334 L262,344 L224,320 L188,290 L152,266 L96,220 L30,182 L14,140 L4,84 L0,64 Z";

/** Singapore, as seen from the Johor shore: the strait between is the narrow channel along its north coast. */
export const SINGAPORE_PATH = "M303,373 L322,356 L346,337 L364,335 L384,338 L402,343 L424,349 L446,355 L441,370 L424,382 L404,392 L384,401 L362,394 L342,384 L322,380 Z";

/** The shoreline drawn over the land. It gives way where it would run through a district's name, and through the
 * count beneath that name when the district has opportunities on record. */
export const johorCoast = (countedByDistrict: Record<string, number>): string => {
  const counted = (countedByDistrict.pasir_gudang ?? 0) > 0;
  return JOHOR_PATH.replace("L436,270 L470,319 L498,354", counted ? "L436,270 L450,290 M476,326 L498,354" : "L436,270 L450,290 M464,310 L470,319 L498,354");
};

/** The districts the platform holds opportunities for. */
export const CORRIDOR_PLACES: CorridorPlace[] = [
  { key: "segamat", label: "Segamat", x: 34, y: 22, anchor: "start", dx: 11, dy: 4, corridor: false, beyond: "north" },
  { key: "batu_pahat", label: "Batu Pahat", x: 56, y: 184, anchor: "start", dx: 11, dy: 4, corridor: false },
  { key: "kluang", label: "Kluang", x: 196, y: 122, anchor: "end", dx: -11, dy: 4, corridor: false },
  { key: "senai", label: "Senai", x: 310, y: 270, anchor: "end", dx: -12, dy: -2, corridor: true },
  { key: "johor_bahru", label: "Johor Bahru", x: 346, y: 314, anchor: "end", dx: -13, dy: 14, corridor: true },
  { key: "pasir_gudang", label: "Pasir Gudang", x: 422, y: 320, anchor: "start", dx: 13, dy: -16, corridor: true },
  { key: "pengerang", label: "Pengerang", x: 492, y: 356, anchor: "start", dx: 13, dy: -4, corridor: true },
];

/** Towns shown for position only: they carry no opportunities of their own. */
export const CORRIDOR_TOWNS: Array<{ label: string; x: number; y: number; anchor: "start" | "end"; dx: number; dy: number }> = [
  // Named above its point: the supplier route from Kluang to Senai passes through the town.
  { label: "Kulai", x: 296, y: 248, anchor: "start", dx: 7, dy: -6 },
  { label: "Pontian", x: 226, y: 322, anchor: "end", dx: -8, dy: 12 },
];

export const placeAt = (key: string): CorridorPlace | undefined => CORRIDOR_PLACES.find((p) => p.key === key);

/** Where a district's count sits, relative to the district's point. It is normally under the name; where that place
 * falls on a coastline or runs past the edge of the frame, it is set out here. */
const COUNT_POSITION: Partial<Record<string, { dx: number; dy: number; anchor?: CorridorPlace["anchor"]; above?: boolean }>> = {
  // The shore runs under Johor Bahru's name, so its count sits above the name instead.
  johor_bahru: { dx: -24, dy: -1, above: true },
  // Pengerang is at the eastern edge of the frame: its count sits lower, ending where the name ends.
  pengerang: { dx: 79, dy: 31, anchor: "end" },
};
export const countPosition = (place: CorridorPlace): { dx: number; dy: number; anchor: CorridorPlace["anchor"]; above: boolean } => {
  const set = COUNT_POSITION[place.key];
  return set ? { dx: set.dx, dy: set.dy, anchor: set.anchor ?? place.anchor, above: Boolean(set.above) } : { dx: place.dx, dy: place.dy + 15, anchor: place.anchor, above: false };
};

/** The corridor itself: the industrial axis from Senai through Johor Bahru and Pasir Gudang to Pengerang. */
export const CORRIDOR_ROUTE = "M310,270 L346,314 L422,320 L492,356";
/** Supplier routes that feed the corridor from inland districts. */
export const FEEDER_ROUTES = ["M34,22 L196,122 L310,270", "M56,184 L196,122", "M296,248 L310,270"];
/** The Johor–Singapore Causeway, and the sea link from Pasir Gudang to Singapore's east. */
export const CAUSEWAY = "M346,314 L346,337";
export const SEA_LINK = "M422,320 L441,362";
/** The second crossing, from the Johor shore at Tanjung Kupang to Tuas. */
export const SECOND_LINK = "M284,342 L303,373";
