# SEZLink — Architecture & Decision Record

## The workflow, end to end

```
documents (PDF, Word, Excel)
   → document reader            Azure AI Document Intelligence, or the local reader when it is not configured
   → passages + evidence        every passage keeps its page, worksheet row or paragraph
   → hybrid retrieval           wording search + meaning search, fused, each hit with the reason it was found
     + knowledge graph          relationships read from stored records
   → verification               a person decides; a rule checks what can be checked against the records
   → readiness / eligibility    computed scores, never a language model
   → constraint optimisation    Google OR-Tools CP-SAT decides which partner plans are feasible
   → Next.js dashboard          shows these outputs, with technical detail in expandable views
```

Every stage talks to the next through stored rows. Nothing on screen is produced by the interface alone.

## System shape

Modular monolith, two processes.

- **`backend/`** — FastAPI, SQLAlchemy 2, Alembic, SQLite by default.
  - `app/domains/` — decision engines that take plain data in and return plain data out:
    `readiness.py` (weighted score), `matching.py` (requirement by requirement against a business's records),
    `consortium.py` (the optimisation model), `knowledge_graph.py` (relationships read from stored rows),
    `profile.py` (one business's records assembled for the other engines).
  - `app/services/` —
    `di/` document reading (`local.py`, `azure.py`, `excel.py`, `canonical.py`),
    `documents.py` (upload validation, chunking), `pipeline.py` (the six processing steps and their recorded timings),
    `extraction.py` (requirements from a tender, with quotations checked against the text),
    `evidence_extractor.py` (facts suggested from a supporting document, unconfirmed until the owner reviews them),
    `retrieval.py` (hybrid search), `evidence_retrieval.py` (search over stored passages), `retrieval_eval.py` (labelled checks),
    `embeddings.py` (vector providers), `llm.py` (optional model provider), `reports.py` (Word export).
  - `app/api/` — REST routers under `/api/v1`: `auth`, `smes`, `opportunities`, `documents`, `evidence`, `graph`,
    `consortium`, `workspace`, `system`.
- **`frontend/`** — Next.js 16 App Router, TypeScript, Tailwind CSS v4.
  - `/api/*` is proxied to the API through `next.config.ts` (`BACKEND_INTERNAL_URL`; fixed at build time in a
    production build, read at start-up in development). `dev.sh` starts both servers.
  - Pages under `app/(app)/`; working components under `components/atlas/`, shared marks and the shell under
    `components/corridor/`. Fonts are self-hosted: Space Grotesk, Archivo, Geist, IBM Plex Mono.

## Decisions

### 1. Reading documents

- `services/di/__init__.py` chooses the reader. With `SEZLINK_AZURE_DI_ENDPOINT` and `SEZLINK_AZURE_DI_API_KEY` set,
  every file goes through Azure AI Document Intelligence (`prebuilt-layout` for all supported formats, plus
  `prebuilt-contract` for PDF and image contracts and tenders when `SEZLINK_AZURE_DI_CONTRACT_FIELDS` is on).
  The model plan differs by file type because not every model reads every format; `/system/capabilities` returns it.
- Without the service, the local reader reads PDF (PyMuPDF), Word (python-docx) and Excel (openpyxl) from the text
  they already contain. A scan or photo has no text layer, so it is refused with a message that names the service
  to connect, rather than stored as if it had been read.
- Both readers return the same canonical shape (`di/canonical.py`): pages, ordered blocks, and a locator on every
  block. A locator is a page and bounding box for PDF, a paragraph index for Word, a worksheet, row and cell range
  for Excel. Locators travel with each passage into the database and out to the interface.
- Uploads are untrusted input: extension, file signature and size are checked before anything is stored
  (15 MB by default). A quotation that cannot be found again in the document is never shown as a quotation.
- What a reader extracts is not verified. It becomes evidence only when the owner confirms it.
- **Status:** the Azure reader is written against the official SDK (`azure-ai-documentintelligence`) and covered by
  tests that use recorded service responses. It has not been run against the live service, because no endpoint or
  key exists on the build machine.

### 2. Hybrid retrieval

- `services/retrieval.py` runs two searches and fuses them by reciprocal rank fusion (RRF, k = 60):
  - **Wording (BM25)** finds exact terms: certificate numbers, standards, figures, tolerances.
  - **Meaning (vectors)** finds a passage that says the same thing in different words.
  - They fail in different places, so neither replaces the other. A minimum-match rule keeps a weak wording hit
    from outranking a strong one inside the fusion, and a deterministic re-ordering (term coverage, exact
    identifiers) breaks ties. The four strategies (`lexical`, `semantic`, `hybrid`, `hybrid_rerank`) can be compared;
    `hybrid_rerank` is the default.
- Vectors come from the first of these that is available: a configured embeddings API, a semantic model that runs on
  the machine (`BAAI/bge-small-en-v1.5`, 384 dimensions, downloaded once into `.cache/semantic-models`), or hashed
  word features, which are not semantic and are labelled that way.
- Every hit carries its explanation: which methods found it, at what rank, which query terms and identifiers it
  contains, and its source reference. The interface shows this beside each passage.
- **Quality is measured**, not assumed. `data/demo/retrieval_eval.json` pairs 38 questions with the passage that
  answers each (document, page, exact wording). `/retrieval/evaluation` runs every strategy over the stored passages
  and reports recall, MRR, nDCG and top-1 rate, the questions no method answers, and where one method succeeds and
  the other fails. On the demonstration set (22 documents, 76 passages), top-5 recall is 89.5 % for wording alone,
  77.6 % for meaning alone and 94.7 % for the fusion; the fusion with re-ordering puts the right passage first for
  79.0 % of questions, against 71.0 % for wording alone. Two questions are answered by no method.
  These numbers describe a small synthetic set and are a regression check for the settings, not a benchmark. The
  Settings page shows them with that caveat.

### 3. Knowledge graph

- `domains/knowledge_graph.py` builds the graph from rows each time it is used: businesses, certifications,
  capabilities, documents, buyer requirements, readiness requirements, opportunities and districts are nodes; every
  edge stands for a record that exists in the relational database (a certification, a capability, an evidence link,
  a review decision, or the target of a requirement's rule). It cannot drift from the data, and nothing in it exists
  only for drawing.
- The graph was inspected before a store was chosen: every question asked here is one to three hops through foreign
  keys over a few hundred nodes, so the relationships stay in PostgreSQL or SQLite rather than moving to a second
  store that would have to be kept in step. The traversal layer does not depend on how edges are loaded.
- It answers: which businesses complement this one (`/graph/partners`), who holds a certificate
  (`/graph/certifications/{standard}/holders`), who could contribute to an opportunity
  (`/graph/opportunities/{id}/contributors`), which relationships close a capability gap (`/graph/gaps/{code}/closers`),
  and which requirements have evidence. The relationship map on *Partners & Consortium* draws `/graph/view`.
- Who meets a requirement is decided by the matching engine from verified records; the graph explains that result by
  naming the path.

### 4. Evidence verification and explainable recommendations

Four kinds of information are kept apart everywhere they appear:

| Kind | Where it comes from | How it is labelled |
|---|---|---|
| Extracted by the reader or a model | a suggestion from an uploaded file, or a requirement read from a tender | "awaits your confirmation"; never counted until confirmed |
| Declared by the user | a status the owner states without a document | origin `owner_declared`; scores partial credit |
| Verified evidence | a document on file, confirmed by the owner | origin `document_confirmed`, `retrieval_confirmed` or `owner_upload`, with who confirmed it and when |
| Missing evidence | nothing on file | "Missing evidence", which is not the same as a missing capability |

- A status cannot be set to "verified" without a document on file. A status the owner changes by hand becomes a
  declaration, and the verified records behind the earlier status are kept as `superseded` for the audit trail and
  excluded from the profile and the graph.
- A requirement read from a tender is checked by a rule where its wording allows one (capacity, certification,
  capability, a profile field), and by a person otherwise. A person can confirm a passage found by search, attach a
  file, or state the status; each decision records who made it, when, and on which passage.
- Confidence numbers exist only where a model or reading service produced one. A rule match has none, and the
  interface says so.

### 5. Feasibility is decided by the solver, never by a language model

- `domains/consortium.py` is a mixed-integer model solved by **Google OR-Tools CP-SAT** (exact enumeration is the
  fallback when OR-Tools is not installed, and a test checks that both agree): the lead is always in; each candidate
  is in or out with an allocation between zero and its available capacity; the total reaches the required volume
  plus the objective's headroom; at most `max_members` businesses; included partners are forced in, excluded ones out.
  Objectives, in order: fewest unmet mandatory requirements, then lowest cost, lowest cost with 10 % headroom, and
  spreading the volume so no business supplies more than 60 %.
- A requirement nobody in the plan meets with evidence is reported as unmet, never hidden. Each plan carries one of
  four verdicts: `complete`, `requirements_open` (volume reached, mandatory requirements still unmet), `shortfall`
  (no admissible combination reaches the volume), `incomplete` (other rules not satisfied), the solver's own outcome
  (OPTIMAL, FEASIBLE, INFEASIBLE, UNKNOWN), and a line per constraint checked against the plan's own numbers.
- The same rule applies to matching: "can bid alone" holds only when every mandatory requirement is met with
  evidence or confirmed after review.
- A language model, where one is configured, is used only for requirement extraction and for answering questions
  over passages. It is never used for readiness scores, opportunity matching or consortium feasibility, and the
  Settings page lists both what it is used for and what it is never used for.

### 6. Readiness and matching stay deterministic

- `domains/readiness.py`: each of six dimensions carries a weight; a criterion backed by a document scores in full,
  a self-declared criterion scores half, evidence that fails a check scores like a declaration, a claim without any
  document is "missing evidence", "no" is "not in place", and not-applicable criteria leave the denominator.
- `domains/matching.py` caps the fit at mandatory coverage, so failing a mandatory clause cannot give a high score.
  Its recommendation groups the requirements still open by reason (needs review, self-declared, unchecked, not met,
  no evidence).

### 7. Privacy and roles

- The session is a JWT in an `HttpOnly`, `SameSite=Lax` cookie (`security.py`).
- Only an owner or an administrator can change anything (`assert_sme_write`). A business's supporting documents are
  private to that business and administrators (`assert_document_read`); an owner can see which records another
  business holds, because that is what partner discovery needs, but not its documents. Buyers' tenders are shared.
- Every search, confirmation, decision, upload and plan is written to the audit log with who did it.

### 8. SQLite by default

- SQLite (`backend/sezlink.db`) lets the whole system run with nothing else installed, and is seeded with the
  labelled demonstration set on first start. The same relational schema is kept under Alembic for PostgreSQL
  (`SEZLINK_DATABASE_URL`). PostgreSQL has not been run on the build machine.

## API surface

| Area | Endpoints |
|---|---|
| Session | `POST /auth/login`, `/auth/demo-login`, `/auth/logout`, `GET /auth/me` |
| Business profile | `GET/PATCH /smes/{id}`, capabilities, machines, certifications, indicators, `GET /smes/{id}/readiness` |
| Documents | `POST /documents/upload`, `POST /documents/{id}/process`, `GET /documents/{id}` (passages, steps, suggestions), page images, `/sheets/{n}`, `/locate`, `POST /documents/{id}/ask`, `/confirm-evidence` |
| Evidence | `POST /evidence/search`, `/evidence/confirm`, `/evidence/review`, `GET /evidence/requirements/{id}` |
| Knowledge graph | `GET /graph/summary`, `/graph/partners`, `/graph/view`, `/graph/certifications/{standard}/holders`, `/graph/opportunities/{id}/contributors`, `/graph/gaps/{code}/closers` |
| Opportunities | `GET /opportunities`, `POST /opportunities/analyze`, `POST /matching/analyze` |
| Consortium | `GET /consortium/candidates`, `POST /consortium/optimize`, `/consortium/save`, `GET /consortium/saved` |
| Reports and settings | `GET /reports/readiness`, `/reports/readiness.docx`, `GET/PATCH /settings`, `/settings/rubric`, `POST /settings/reseed`, `GET /audit` |
| System | `GET /system/capabilities`, `GET /retrieval/evaluation` |

Errors use one shape: `{"error": {"code", "message", …}}`.

## Tests and checks

- `cd backend && .venv/bin/python -m pytest -q` — 109 tests against a temporary database and storage folder
  (`tests/conftest.py`), covering the engines, reading (including recorded service responses), retrieval and its
  evaluation, the graph, evidence review and provenance, the solver's verdicts and the report, the schema upgrade,
  the activity log's wording, and the request an embeddings API receives.
- `cd frontend && npx tsc --noEmit -p . && npx eslint .` — type-check and lint.
- `backend/scripts/eval_retrieval.py` and `eval_fusion.py` — retrieval settings against the labelled set.
