# Product

<!-- impeccable:product-schema 1 -->

<!-- Written 2026-12-08 from the user's written brief and product specification, without an interview,
     because the user instructed: "Use your design judgement to make decisions. Do not ask me to approve
     every individual design choice." Facts taken directly from the brief or specification are unmarked.
     Facts inferred by the builder are marked [inferred]. -->

## Platform

web

## Stack

Pinned by the user's specification: Next.js (App Router) + TypeScript + Tailwind + shadcn/ui + Lucide +
Recharts + React Hook Form + Zod on the frontend; FastAPI + Pydantic + SQLAlchemy + Alembic on the backend;
PostgreSQL + pgvector; Google OR-Tools; PyMuPDF + python-docx; modular monolith.
[inferred] The build machine has no Docker or PostgreSQL, so the default connection is SQLite with the same
relational schema and an in-process vector search; PostgreSQL is the configured production path via
`SEZLINK_DATABASE_URL`. [inferred] No model or embedding key is configured on the build machine, so the default run
is a clearly labelled mode (requirements found by wording rules, questions answered with passages, a semantic model
that runs on the machine) behind provider abstractions.

[spec 2026-12-10] Document intelligence is Azure AI Document Intelligence, with the model chosen per file type; the
build machine has no endpoint or key, so PDF, Word and Excel are read locally there and the interface says so.
Retrieval is hybrid (wording and meaning), the capability graph is read from structured relational records, and
consortium plans come from Google OR-Tools. None of these may be simplified away, and none may be shown as working
when it is not.

## Users

- **Primary: Johor SME owners and their operations staff.** They want to take part in JS-SEZ supply-chain
  opportunities and need to know what buyers require, what they can already prove, what is missing, and who
  could fill the gaps. The MVP prioritises this experience.
- **Industrial buyers:** review potential supplier capabilities and the evidence behind them.
- **Business development organisations:** see SME capability gaps and collaboration possibilities.
- **Platform administrators:** manage demonstration data, opportunities and rubric settings.

Also present, and part of how the product is judged: competition judges and industrial organisations viewing a
short demonstration. [inferred] They see it once, on a laptop, in a two-minute video.

## Product Purpose

SEZLink turns fragmented SME business information into structured, actionable industrial readiness
intelligence, so smaller Johor manufacturers can take part in supply chains they would otherwise be screened
out of. The journey it must make obvious to a first-time user:

Business Profile → Documents & Review → Readiness Assessment → Opportunity Matching → Gap Identification → Partner Collaboration.

Success means an SME owner can answer, with evidence: *what do buyers require, what can I show for it, what
exactly is missing, and who could close that gap with me.*

## Positioning

Scores, matches and feasibility are computed and explainable; the model only extracts and explains. Every
claim carries an evidence status and every requirement cites its source page. It is decision support, never an
accreditation: it does not qualify suppliers for contracts.

## Operating Context

- Buyers publish requirements in tender and RFQ documents (PDF, DOCX) written in formal procurement language.
- SMEs hold their evidence as certificates, procedure documents, production records and machinery lists, often
  scattered across folders and people.
- Johor's industrial districts run as a corridor: Senai, Johor Bahru, Pasir Gudang, Pengerang, with
  Singapore across the strait. Every SME and opportunity in the data carries a district.
- A supplier is often too small for one order alone, so several SMEs must act together as a consortium.
- Competition rules: submissions close 15 Dec 2026; a video of at most two minutes; demonstration data must be
  synthetic; false information disqualifies.

## Capabilities and Constraints

- Four modules: SME Readiness Intelligence; Opportunity Matching; Document Intelligence; Consortium Simulator.
- Readiness has six dimensions (Digital, Operational, Quality and Certification, ESG, Workforce, Industrial
  Capability) with configurable weights and explicitly defined criteria.
- Evidence statuses: Verified, Self-declared, Needs verification, Missing evidence, Not applicable. Missing
  evidence is never treated as a missing capability.
- Where information came from is shown and kept apart: extracted by a reader or model (unconfirmed until the owner
  reviews it), declared by the user, verified evidence, and missing evidence. Nothing extracted counts as verified
  on its own, and no status can be set to verified without a document behind it.
- A company that fails a mandatory requirement must not receive a misleadingly high match result.
- Documents: upload PDF, Word or Excel (and photos of certificates when the reading service is connected),
  extract with the source kept (PDF page and position, worksheet row and cells, Word paragraph), chunk, embed,
  retrieve by wording and meaning together, extract requirements as validated structured output, and attribute
  every requirement to its source. The system never invents a quotation, page number, confidence value or
  verification result, and reports insufficient evidence explicitly. Retrieved passages can be inspected: why one
  was retrieved and how it relates to a requirement.
- Consortium plans come from constraint optimisation (OR-Tools), not from a language model. A language model
  never declares a plan feasible; the plan shows the solver's result, the partners and their contributions, the
  cost, and every rule satisfied or unmet, in words a non-technical owner can follow. Nothing may imply that
  recommended SMEs have agreed to collaborate.
- Ordinary users are not shown raw technical detail; it sits in expandable methodology views where it helps.
- Uploaded documents are untrusted input, private to their SME, and never described as independently
  authenticated.
- All demonstration companies, people, figures and documents are synthetic and labelled as such.
- No real company names may be paired with invented capabilities. No invented statistics.
- Roles: SME owner, administrator, read-only viewer. [inferred] Three roles, derived from the four user types.
- Not built: model fine-tuning, microservices, account self-registration, a dedicated graph database. [inferred]
  Follows the spec's exclusions and the inspection of the existing implementation: the graph's questions are one to
  three hops over stored rows, so a second store would only have to be kept in step with the first.

## Brand Commitments

- Name: **SEZLink**. Tagline: "Connecting SME Capabilities to Industrial Opportunities."
- The user rejected logo work for now: a plain wordmark is used; the team will make a mark later.
- The user chose the **Corridor** direction and asked for it to be expanded into a complete identity, with the
  Johor–Singapore relationship, industry, connectivity, credibility and transparency communicated through
  composition, navigation, diagrams, data visualisation and typography; not through colour changes alone.
- Explicitly rejected: generic AI SaaS templates, interchangeable admin dashboards, identical card grids,
  purple/blue gradients, glowing backgrounds, decorative shapes unrelated to the product, a sidebar-first app.
- Theme named by the user's specification: Industrial Intelligence: Precision, Clarity and Trust.
- Animation: a moderate amount, meaningful feedback over decoration, reduced-motion respected.

## Evidence on Hand

- A synthetic dataset authored for this product: SMEs across ten Johor-relevant sectors, industrial
  opportunities with differing technical requirements, a rubric of 24 criteria, and a synthetic tender document
  with page references. Located in `data/demo/` once seeded.
- Nothing else. There are **no real customers, testimonials, usage statistics, benchmarks, contracts or
  partnerships**, and none may be invented. Commercial figures exist only as labelled synthetic values.

## Product Principles

1. Measured, cited, verified: show the evidence status and the source, or say it is missing.
2. Compute, then explain: every number can be traced to criteria, documents and pages.
3. Missing evidence is not missing capability; say which one is unknown.
4. Decision support only: meets, needs verification, or gap. Never "qualified".
5. Show the whole journey, then one clear next step.
