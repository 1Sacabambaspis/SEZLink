# SEZLink

**Connecting SME Capabilities to Industrial Opportunities** — built for the **Johor Innovation Challenge 2026** (Problem Statement 1: *SME Readiness for JS-SEZ Industries*; focus area: *SME Economic Participation: Digital & ESG Integration*).

> **Synthetic demonstration notice:** The 16 businesses, 6 buyer tenders, 16 supporting documents (PDF and Excel), readiness rubric and score history that the application seeds on first start are synthetic demonstration data, generated from `backend/app/demo_content.py`. No real companies, tenders or certificates are depicted, and the interface labels demonstration files. Uploaded documents are user-provided and are never described as independently authenticated.

**How it works:** [docs/architecture.md](docs/architecture.md) describes the pipeline (document reading, hybrid retrieval, the knowledge graph, evidence verification, the solver), every decision behind it, the API surface and what has and has not been run against a live service. [DESIGN.md](DESIGN.md) covers the interface and [PRODUCT.md](PRODUCT.md) the product brief.

---

## Quick Start

### One command

First time only, install both halves:

```bash
(cd backend && python3 -m venv .venv && .venv/bin/pip install -r requirements.txt)
(cd frontend && npm install)
```

Then, from this folder:

```bash
./dev.sh
```

This starts the API on port **8042** and the web app on port **3000**, and keeps both running until you press Ctrl+C.

- **Landing page:** http://localhost:3000
- **Workspace:** http://localhost:3000/overview (opens straight into the demonstration owner's session)
- **Sign in with a role:** http://localhost:3000/login
- **API documentation:** http://127.0.0.1:8042/docs

Those addresses only work while the servers are running. If a page says **Not connected**, the web app is up but the API is not: start it and press *Try again*.

### Other ports

| Server | Default address | Change it with |
|---|---|---|
| API (FastAPI) | `http://127.0.0.1:8042` | `SEZLINK_BACKEND_PORT=<port> ./dev.sh` |
| Web app (Next.js) | `http://localhost:3000` | `PORT=<port> ./dev.sh` |

If `dev.sh` reports that a port is already in use, another program is holding it. `lsof -nP -iTCP:<port> -sTCP:LISTEN` shows which one. The API does not use port 8000, which local servers often occupy.

### Started separately

```bash
cd backend && ./.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8042 --reload --timeout-keep-alive 300   # API
cd frontend && npm run dev                                                                         # web app
```

### Production build

```bash
cd frontend
BACKEND_INTERNAL_URL=http://127.0.0.1:8042 npm run build
npm start
```

`BACKEND_INTERNAL_URL` is the address the web app uses to reach the API. A production build fixes it at build time; in development it is read whenever the dev server starts, and `dev.sh` sets it for you.

---

## Demo Accounts (Password: `demo-password`)

One-click role login is available on `/login`, and the role can be switched from the workspace header:

| Role | Email | Capabilities |
|---|---|---|
| SME Owner | `owner@tepaktek.demo` | Edit TepatTek Precision's file, upload private evidence, run matching, document analysis & consortium plans |
| Administrator | `admin@sezlink.demo` | Full access, adjust readiness rubric weights, reseed demo data |
| Agency Viewer | `agency@sezlink.demo` | Read-only access across readiness, opportunities and reports |

---

## Running Tests & Builds

```bash
# Backend: 117 tests, run against a temporary database and storage folder (never the demonstration data)
cd backend && ./.venv/bin/python -m pytest -q

# Frontend: type-check, lint, production build
cd frontend && npx tsc --noEmit -p . && npx eslint . && npm run build
```

What the tests cover: the readiness, matching and solver engines (including the solver against exact enumeration and its four verdicts), document reading for PDF, Word and Excel plus recorded Azure AI Document Intelligence responses, hybrid retrieval and its labelled quality check, the knowledge graph, evidence review and provenance, the schema upgrade, the activity log's wording, and the request an embeddings API receives.

## Configuration (`.env.example`)

Copy `.env.example` to `.env` at the project root. Every service is optional; with nothing configured the application runs self-contained and says so on its Settings page.

| Setting | What it does | Without it |
|---|---|---|
| `SEZLINK_DATABASE_URL` | PostgreSQL for the same relational schema (Alembic migration in `backend/`) | SQLite at `backend/sezlink.db`, seeded with the demonstration data on first start |
| `SEZLINK_AZURE_DI_ENDPOINT`, `SEZLINK_AZURE_DI_API_KEY` | Azure AI Document Intelligence reads every file: layout, tables, scanned PDFs, photos, Word and Excel, with a measured word confidence per page | PDF, Word and Excel are read locally from the text they contain; scans and photos are refused with an explanation |
| `SEZLINK_LLM_BASE_URL`, `SEZLINK_LLM_API_KEY`, `SEZLINK_LLM_MODEL` | Any OpenAI-compatible chat model, used only to extract requirements from tenders and to answer questions over passages, with every quotation checked against the document | Requirements are found by wording rules and questions return the most relevant passages; both are labelled |
| `SEZLINK_EMBEDDING_*` | An OpenAI-compatible embeddings API for the meaning half of search | A semantic model runs on the machine (`BAAI/bge-small-en-v1.5`, about 64 MB, downloaded once into `.cache/`) |
| `SEZLINK_RETRIEVAL_*` | Search tuning (fusion, minimum wording match, re-ordering) | Values measured on the labelled set in `data/demo/retrieval_eval.json` |

Readiness scores, opportunity matching and consortium feasibility never depend on a language model or an external service.

---

## Honest Implementation Status

- **Built and run here:** document reading for PDF, Word and Excel with a source reference on every passage (page, worksheet row and cells, or paragraph); the six-step processing pipeline with measured timings; hybrid wording + meaning retrieval with an explanation on every hit and a labelled quality check; the capability knowledge graph read from stored records; owner confirmation of extracted facts and of tender requirements; deterministic readiness and matching engines; the Google OR-Tools CP-SAT consortium model with a verdict and a constraint-by-constraint check on every plan; role-based access, an activity log and a Word report; and the Next.js interface at 1440, 1024, 768 and 390 pixels.
- **Implemented against the official SDK, not run against the live service:** Azure AI Document Intelligence (`azure-ai-documentintelligence`). The reader is exercised in tests with recorded service responses because no endpoint or key exists on the build machine. The Settings page reports it as *not connected*.
- **Not run in this environment:** PostgreSQL (the schema and Alembic migration are verified on SQLite), and live calls to a language model or embeddings API (covered with a mocked provider).
- **What the numbers mean:** retrieval quality figures (for example 94.7 % of 38 labelled questions answered within the top 5 passages) describe the synthetic demonstration documents. They are a regression check for the search settings, not a benchmark.
- **Not built:** account self-registration, model fine-tuning, a dedicated graph database (see the decision record in `docs/architecture.md`).
