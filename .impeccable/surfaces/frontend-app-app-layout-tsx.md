---
version: 1
slug: "frontend-app-app-layout-tsx"
primary_target: "frontend/app/(app)/layout.tsx"
related_targets: []
---

---
version: 1
slug: "frontend-app-app-layout-tsx"
primary_target: "frontend/app/(app)/layout.tsx"
related_targets: []
---

Scope: authenticated application shell and its pages (`frontend/app/(app)/layout.tsx` and children: overview, business, analysis, readiness, opportunities, consortium, reports, settings). Visitor mode: **Operate**.

Audience: an SME owner or operations staff member, at a desk, checking readiness and opportunities. Task: know where the business stands, what needs attention first, and act on it. Important states: loading skeletons, empty (no documents, no opportunities passing a filter), error with recovery, success confirmations. Frequency: a few focused sessions. Constraints: all data computed server-side; evidence statuses with icon and label; the synthetic-demo label always visible; 1440 / 1024 / 768 / 390.

## Direction contract

THESIS: A calm enterprise workbench. A midnight-navy rail carries the six-stage workflow, a warm-white canvas holds white cards that each do one job, and a dark analytical panel is spent only where a result deserves it. It refuses the banner-and-stamp look of the previous build and a grid of identical metric cards.

OWN-WORLD: The Signal system. Midnight Navy navigation; Warm White ground; White cards with a hairline border or a soft shadow, never both; Signal Teal reserved for primary actions, selection and progress; Steel Blue for self-declared information; amber for review, red for gaps, green for verified evidence. Manrope headings, Inter text, IBM Plex Mono for codes, page references and units. Ten-pixel corners on controls, fourteen on cards.

STORY: The owner opens Overview, reads one sentence on where the business stands, takes the first ranked action, and can open the source behind any number.

FIRST VIEWPORT: A 64px top bar (breadcrumb, search, view-as role, profile) over a 248px navy sidebar: wordmark, the business, a grouped workflow with icons and a teal active indicator, and a user section. On Overview: a welcome header with one primary action; four compact indicators in a row; a 7:5 split of readiness bars and the opportunity pipeline.

FORM: seed: none (pinned) The brief fixes the shell in words: "Desktop: Sidebar approximately 240–260px. Top navigation approximately 64px. Main content with approximately 28–36px gutters", the palette "Midnight Navy: #101D2D … Signal Teal: #2D8278", and "Primary: Filled signal teal".

Signature move: the evidence bar. One stacked horizontal bar (verified, self-declared, open) drawn at four scales: a KPI, a readiness category, a tender's mandatory requirements, and a consortium's capacity split.
Motion grammar: 160–220ms fade-and-rise on route change; 120–180ms on controls; bars and charts draw once when their data arrives; skeletons while loading; reduced motion keeps colour and opacity changes and drops movement.
Unresolved: rubric weights beyond the prototype defaults; band thresholds are a labelled prototype convention.

FINISH: unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance
