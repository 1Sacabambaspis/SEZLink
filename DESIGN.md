# SEZLink — Design system: "Industrial Atlas"

The record of the design tokens and component standards the interface is built from. The code in
`frontend/app/globals.css` is the source of truth; this file explains it.

## Direction

Industrial editorial design on a navy and teal palette: dark analytical panels for figures and maps, a warm-white
working canvas, white cards, and one accent colour reserved for the primary action, selection and progress. The
Johor–Singapore corridor is drawn as an original schematic from the true positions of its places (`frontend/lib/corridor.ts`),
and every number on screen is computed by the service for the signed-in business. The public product name is
**SEZLink**. Nothing in the interface frames the product as a competition entry, and synthetic demonstration data is
always labelled as such.

## Colour

| Token | Value | Used for |
| --- | --- | --- |
| `navy-950` … `navy-300` | `#0b1522` `#101d2d` `#1c2b3a` `#27394b` `#35536d` `#5b7c99` `#8fa9c0` `#b9c6d2` | Sidebar, dark panels, map water, tints on light grounds |
| `ink` `ink-2` `ink-3` `ink-4` | `#1c2b3a` `#41536a` `#53657b` `#5b6d83` | Text on light grounds: primary, secondary, muted, placeholder |
| `canvas` `surface` `surface-2` | `#f5f6f4` `#ffffff` `#eef1f1` | Page ground, cards, quiet fills |
| `line` `line-2` `line-3` | `#e1e6ea` `#cfd7de` `#aebac7` | Dividers, card edges, control borders |
| `teal-900` … `teal-50` | `#0f3a36` `#174b46` `#1f625c` `#24706a` `#2d8278` `#4a9e93` `#8fc8bf` `#bfe0d9` `#ddefea` `#eff7f4` | Primary action (`teal-500` fill), links (`teal-700`), selection, progress, the corridor route |
| `paper` `on-dark-2/3/4` | `#f5f6f4` `#b9c6d2` `#9db0c1` `#8ca0b3` | Text on dark grounds (each at least 4.6:1 on `navy-900`) |
| `success` / `success-tint` | `#14713a` / `#dcf2e5` | Met with confirmed evidence |
| `declared` / `declared-tint` | `#2b5d8c` / `#e2eaf3` | Stated by the business; no confirmed document yet |
| `warning` `warning-bar` / `warning-tint` | `#8a5600` `#b07614` / `#fbefd8` | A document is on file but has not been checked |
| `danger` / `danger-tint` | `#b3261e` / `#fbe5e3` | Not met, or not in place |
| `na` / `na-tint` | `#54667b` / `#edf0f3` | Missing evidence (never red: it is not a missing capability) and not applicable |

One meaning per colour. Green appears only for something met with confirmed evidence; red only for something not met
or not in place; amber only where a person still has to review.

## Typography

| Role | Face | Weight / size |
| --- | --- | --- |
| Headings and figures | Manrope Variable (`@fontsource-variable/manrope`) | 600; page title 2rem, section heading 1.75rem, hero 2.5rem, 3.25rem from 640px, 3.5rem from 1024px |
| Text and controls | Inter Variable (`@fontsource-variable/inter`) | 14–16px body (`text-sm` 14px, `text-body` 15px, 16px prose); line-height 1.5–1.6 |
| Codes, units, page references | IBM Plex Mono 400/500/600 | 12–13px, tabular numerals (`tnum`) |

- Tracking never goes below `-0.028em`. Headings use `text-wrap: balance`, paragraphs `text-wrap: pretty`.
- The page container stops at 1280px, so nothing is enlarged beyond that width: the hero headline stays at 3.5rem (a larger size strands "SME" on a line of its own), and the header holds the wordmark, the seven topics and two actions, no tagline.
- No text smaller than 12px. Mono is for codes, measurements and references, not for decoration.
- Text inside a scaled SVG (the corridor maps, the plan diagram) is sized so that it still draws at 12px or more at the narrowest width the figure is drawn at. Below that width the figure keeps its minimum width and scrolls, with a hint on phones, instead of shrinking its labels. A label never sits over another or has a line through it: positions that need care are set in `frontend/lib/corridor.ts`.
- Every heading says what its section is; there is no label set above a heading.

## Spacing, size and shape

- Inputs are 44px high (`.input`); compact toolbar inputs and standard buttons are 40px (`.input-sm`, `h-10`); large actions 44px (`h-11`). Minimum touch target 40px.
- Label to control 8px (`Field`), field to field 20–24px (`space-y-5` / `space-y-6`), section to section 28–36px, card padding 20–28px (`Card` body).
- Radii: 6 / 8 / 10px on controls, 14px on cards, 18px on large frames and panels. Pills only for small controls.
- Elevation is declared once: a card has a border or a shadow, never both. Shadows are navy-tinted with an offset and a soft blur (`shadow-xs` … `shadow-pop`).
- A callout is a full border plus a tint and a leading icon (`Notice`). No bar down one side of a box.
- Layout: sidebar 248px, top bar 64px; page content in a single column with 12-column grids inside (`xl:grid-cols-12`). Document review is 3fr / 2fr (about 60/40) and stacks below 1280px. The opportunity map sits beside its filters from 1280px and above them below that; the sign-in page shows the corridor map only from 1280px, where its names can be read.

## Components

`frontend/components/signal` — the shared vocabulary:

- `Button` (`ui/button.tsx`): `primary` is the one filled teal action per view; `secondary` the neutral bordered action; `tertiary` text only; `on-dark` and `tertiary-on-dark` for dark panels.
- `Field`: a persistent label, optional hint, error text beside the control, and an `aside` for "from a confirmed document".
- `Segmented` + `TabPanel`: tabs as a real tablist with arrow-key movement.
- `StatusMark`, `StatusGlyph`, `StatusKey`: shape carries the state as well as colour — filled square verified, framed pale square self-declared, half-filled square awaiting review, hollow circle no evidence, crossed square not met.
- `EvidenceBar`, `Meter`, `Badge`, `Card`, `Notice`, `EmptyState`, `LoadError`, `PageHeader`, `Kpi`, `ActivityList` (`Layout.tsx`).

`frontend/components/atlas` — the product's own views: `CorridorAtlasMap`, `ReadinessDimensionTable`, `CriterionDialog`,
`EvidenceWorkspace`, `EvidenceDocumentPanel`, `DocumentSourceViewer`, `DocumentTray`, `PipelineSteps`, `TenderWorkspace`,
`EvidenceSearchPanel`, `RequirementSpan`, `RelationshipMap`, `ConsortiumNetwork`, `CapacityAllocationView`,
`ConstraintReport`, `Methodology`, `SourceReference`.

`frontend/components/landing` — `LandingView` and `CorridorLinks`, the public page. `frontend/components/shell` —
`AppShell` (sidebar, top bar, account and role menu) and `CommandSearch`.

## Motion

- Feedback 100–150ms, routine state change 150–300ms, view transition 300–500ms, one authored entrance 500–800ms. Ease-out `cubic-bezier(0.16, 1, 0.3, 1)`.
- Classes in `globals.css`: `.m-rise` (page arrival), `.m-fade`, `.m-grow`, `.m-grow-y` (bars from real values), `.m-pop` (dialogs, tickets), `.m-slide-left` (navigation drawer), `.tab-panel`, `.route-flow` and `.link-draw` (the corridor illustration), `.skeleton`, `.progress-line` (work that is really under way; never a made-up percentage).
- Landing: the hero staggers in, the corridor's links draw once from the business, text fades in on first view and product captures rise as they arrive.
- With "reduce motion" on: movement stops, opacity fades are capped at 100ms, skeletons do not shimmer, and progress breathes instead of travelling.

## Rules the interface follows

- Plain language first. Technical detail (reader used, search scoring, how a plan was checked) sits in expandable "Technical details" views.
- Extracted information is never presented as verified; a person confirms it. Nothing is invented: figures, sources and verdicts come from the service.
- A consortium plan is called feasible only by the solver's result. Requirements that are open are listed, not hidden.
- Every reference is real and says only what the file records: "Page 5", "Sheet 'Machines', row 4", "Paragraph 7".

## Photography

The landing page uses six licensed photographs (Wikimedia Commons contributors and NASA). Source, author and licence
for each are recorded in `frontend/public/images/CREDITS.md`, with the credit beside the photograph. The `product-*.webp`
files are captures of SEZLink's own pages with its synthetic demonstration data.

## Verification (2026-12-12)

- Backend: `cd backend && .venv/bin/python -m pytest -q` — 117 passed, against a temporary database; the development database was byte-identical before and after.
- Frontend: `npx tsc --noEmit -p .` and `npx eslint .` clean; `npm run build` passed on the final source (Next.js 16.5.1, 13 routes).
- Rendered audit at 2560, 1920, 1728, 1536, 1440, 1024, 768 and 390px over 12 routes (96 page loads): no console errors, no failed requests, no input under 40px, no page wider than its viewport, no element hanging past the window, no text drawn under 12px (SVG text measured at the size its viewBox scale draws it).
- The landing header and headline measured from 1280 to 2560px: the header's last action ends where the hero's photograph ends, and the headline holds four lines.
- Impeccable detector on `frontend/app` and `frontend/components`: 0 findings.
- End-to-end journey through the real interface, on the production build and an isolated copy of the database: 10 steps, 0 problems.
- With "reduce motion" on: the landing and the opportunity map have nothing moving and nothing left faded; the readiness page keeps only two opacity fades under 100ms.
