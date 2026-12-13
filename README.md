# TrustGraph — Explainable Customer Knowledge Graph for B2B Sales

**TrustGraph** is a full-stack application that turns messy, duplicated customer
records from multiple B2B source systems (CRM, ERP, billing exports…) into one
trustworthy, fully traceable **customer knowledge graph** — with every match
explained down to `similarity × weight = contribution` per field.

Built for **CODERED'26 — Track PS01 (Customer Knowledge Graph)**.

---

## 1. Problem statement

Hybrid B2B sales teams accumulate the same customer in many systems: one
rep enters *“Acme Industrial Pvt Ltd”* into the CRM, the ERP knows
*“ACME Industrials Private Limited”* at a different address, and billing has a
third spelling with an old GSTIN. Nobody can answer basic questions —
*how many customers do we actually have? who is this account really?* — and
deduplicating by hand is slow, error-prone and unexplainable.

TrustGraph solves this with a **deterministic, explainable entity-resolution
pipeline**:

1. **Import** customer files (CSV/JSON) with validation, normalization and a
   column-mapping preview — raw values are never modified or destroyed.
2. **Match** records with a transparent engine: blocking → weighted field
   scoring → safety rules → confidence bands. No LLM, no external API, no
   randomness — the same data always produces the same result.
3. **Review** borderline pairs in a human review queue; every decision is
   final, audited and preserved across re-runs.
4. **Unify** accepted matches into golden-record profiles with per-field
   provenance (which value was chosen, from which record, and why).
5. **Explore** the result as a knowledge graph, a Customer 360 profile and an
   append-only audit trail.

**Product rule:** every number shown in the UI comes from real database rows
produced by files the user actually uploaded. Nothing is invented for display.

## 2. Features

| Area | What works today |
| --- | --- |
| Ingestion | CSV + JSON upload, column alias mapping, preview without persistence, record-level validation errors, duplicate-upload protection (content hash), one transaction per import |
| Normalization | Deterministic cleaners for company name (legal-suffix removal), address, phone, tax id (GSTIN-safe), email, website/domain |
| Matching | Blocking (tax id / phone / name tokens / name prefix), weighted scoring with missing-field renormalization, safety rules (`CONFLICTING_TAX_ID`, `SINGLE_FIELD_EVIDENCE`), confidence bands, full per-field evidence + human-readable explanation, idempotent re-runs |
| Review queue | Pending pairs, accept / reject / keep-separate with reviewer + reason, one final decision per candidate (DB-enforced), duplicate protection |
| Profiles | Unified “golden record” customers, anchor-based field selection, per-field provenance with all original values and conflict flags, profile merge history, superseded profiles are kept (never deleted) |
| Knowledge graph | Customer + record nodes, membership and duplicate edges with score/band/status, focus mode, search |
| Dashboard & audit | Real aggregates only, growth series from actual import timestamps, append-only audit trail with filters |
| Frontend | React 18 + Vite SPA: dashboard, data sources, matching workspace, review queue, Customer 360, graph, audit logs, settings; dark/light/system theme; responsive layout |
| Transparency | Every response uses one envelope; every 4xx carries a stable error code; matching evidence is stored, not recomputed |

## 3. Architecture

```mermaid
flowchart LR
    subgraph Client["Browser (React 18 + Vite SPA)"]
        UI["Dashboard · Data Sources · Matching Workspace\nReview Queue · Customer 360 · Graph · Audit · Settings"]
    end

    subgraph Server["FastAPI backend (Python 3.12)"]
        direction TB
        API["REST API\n/api/imports · /api/matching · /api/reviews\n/api/profiles · /api/graph · /api/stats\n/api/audit · /api/config · /api/health"]
        subgraph Services["Service layer"]
            ING["ingestion.py"]
            NORM["normalization.py"]
            MAT["matching.py\n(RapidFuzz, deterministic)"]
            REV["review.py"]
            PROF["profiles.py"]
        end
        DB[("SQLite via SQLAlchemy 2.x\n(PostgreSQL-ready via DATABASE_URL)")]
    end

    FILES["CSV / JSON uploads"] --> API
    API --> ING --> NORM
    ING --> MAT
    MAT --> REV --> PROF
    ING & MAT & REV & PROF --> DB
    API <-->|"JSON envelope {success, data} over /api proxy"| UI
```

**Key design decisions**

- **One database, one transaction per operation.** An import or a matching run
  commits everything or nothing; a merge commits decision + profile + audit
  events together.
- **Raw data is immutable.** `source_records.original_data` keeps the uploaded
  row verbatim; normalized columns are stored alongside it.
- **Matching is persisted, not recomputed.** Evidence rows are written per run;
  re-runs refresh pending candidates in place and never touch decided ones.
- **Explainability is a data model, not a UI trick.** Score, band, action,
  per-field similarity/weight/contribution, safety flags and a multi-line
  explanation are all columns the API returns.

## 4. Technology stack

| Layer | Technology |
| --- | --- |
| Backend | Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2.x, RapidFuzz |
| Database | SQLite (prototype default; PostgreSQL via `TRUSTGRAPH_DATABASE_URL`) |
| Frontend | React 18, TypeScript 5, Vite 5, React Router 6, Recharts, @xyflow/react |
| Tests | Pytest + FastAPI TestClient (225 tests, real isolated SQLite) |
| CI | GitHub Actions: backend pytest · frontend `tsc -b` · production build |

## 5. Screenshots

> Add screenshots here (drag images into `docs/screenshots/` and reference them
> with relative paths so they render on GitHub). Suggested set:
>
> 1. `dashboard.png` — Executive dashboard with real KPI tiles after the demo import
> 2. `import-preview.png` — Upload wizard preview (column mapping + normalized preview)
> 3. `matching-workspace.png` — Candidate list with confidence bands and filters
> 4. `candidate-evidence.png` — “Why matched” per-field evidence panel
> 5. `review-queue.png` — Human review decision dialog
> 6. `customer-360.png` — Unified profile with provenance
> 7. `knowledge-graph.png` — Graph view with member/candidate edges
> 8. `audit-logs.png` — Append-only audit trail

The application is fully runnable without the screenshots — the sections below
reproduce everything locally.

## 6. Installation

**Prerequisites:** Python 3.12+ and Node.js 20+ (Node 22/24 recommended), npm 9+.

```bash
git clone https://github.com/santhoshjogi-dev/TrustGraph.git
cd TrustGraph
```

**Backend** (from `backend/`):

```bash
python -m venv .venv
# Linux/macOS:
source .venv/bin/activate
# Windows (PowerShell):
# .\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

**Frontend** (from `frontend/`):

```bash
npm install   # or: npm ci  (package-lock.json is committed)
```

## 7. Running

**Backend API** (from `backend/`, venv active):

```bash
python -m uvicorn app.main:app --reload --port 8000
```

- Swagger UI: <http://localhost:8000/docs>
- Health: <http://localhost:8000/api/health>

**Frontend dev server** (second terminal, from `frontend/`):

```bash
npm run dev
```

Open <http://localhost:5173> — the dev server proxies `/api/*` to
`http://localhost:8000`, so no CORS setup is needed in development.

**Production frontend build** (from `frontend/`):

```bash
npm run build     # tsc -b && vite build → static files in frontend/dist/
npm run preview   # serve the production build locally
```

If the built frontend is served from a different origin than the API, set the
API base URL at build time (see `frontend/.env.example`):

```bash
VITE_API_BASE_URL=https://api.example.com npm run build
```

## 8. API documentation

Interactive OpenAPI docs: **<http://localhost:8000/docs>**. All responses share
one envelope — success: `{ "success": true, "message": "...", "data": {…} }`,
errors: `{ "success": false, "error": { "code", "message", "details" } }`.

| Group | Endpoints (prefix) | Purpose |
| --- | --- | --- |
| Imports | `POST /api/imports/preview` · `POST /api/imports/upload` · `GET /api/imports` · `GET /api/imports/{batch}` · `…/records` · `…/errors` | Validate/preview/persist files; history, stored rows, failed rows |
| Matching | `POST /api/matching/run` · `GET /api/matching/candidates` · `GET /api/matching/candidates/{id}` · `GET /api/matching/summary` | Run the engine; list/filter candidates; full evidence detail; band counts |
| Review | `GET /api/reviews/queue` · `POST /api/reviews/candidates/{id}/decision` | Human review queue; record one final decision (`merged` / `not_same` / `needs_more_info`) |
| Profiles | `GET /api/profiles` · `GET /api/profiles/{id}` | Unified customers; Customer 360 with members, provenance, history |
| Graph | `GET /api/graph` | Nodes + edges assembled from real rows |
| Stats | `GET /api/stats/overview` | Every dashboard aggregate |
| Audit | `GET /api/audit/events` | Append-only trail with filters |
| Config | `GET /api/config` | Read-only weights, thresholds, limits |
| System | `GET /api/health` | Liveness + database check |

### Matching engine in one paragraph

Records become candidates only when they share a blocking key (exact normalized
tax id, exact phone, any company-name token, or the first 4 characters of the
normalized name); blocks larger than 50 records are skipped deterministically.
Each pair is scored with weights **company_name 0.30 / address 0.25 /
phone 0.25 / tax_id 0.20** — names and addresses via RapidFuzz
`token_sort_ratio`, identifiers via exact match. Fields missing on either side
are excluded and their weight removed from the denominator
(renormalization). Score ≥ 0.90 → `auto_match`, ≥ 0.65 → `review`, below →
`keep_separate` (not stored). Two safety rules always win over the score:
`CONFLICTING_TAX_ID` (both tax ids present but different ⇒ never auto-merge)
and `SINGLE_FIELD_EVIDENCE` (fewer than two comparable fields ⇒ never
auto-merge). Re-runs are idempotent: pending candidates refresh in place,
decided candidates are preserved, nothing is deleted.

## 9. Demo workflow (10 minutes, real data only)

With backend **and** frontend running:

1. Open <http://localhost:5173> — the dashboard shows honest empty states.
2. **Data Sources** → upload `backend/sample_data/matching_crm_export.csv`
   (9 records), review the preview, confirm.
3. Upload `backend/sample_data/matching_erp_export.csv` as source “ERP”
   (9 records; 18 total).
4. Re-upload the same file → friendly `DUPLICATE_BATCH` protection error.
5. **Matching Workspace** → run the engine → 8 pairs evaluated: 4 auto match,
   3 review, 1 kept separate.
6. Click any candidate → per-field evidence (similarity × weight =
   contribution), safety rules and the full explanation.
7. **Review Queue** → open the Zenith Metals pair (conflicting tax IDs) →
   **Reject match** with a note.
8. Open the Nimbus pair → **Accept match** → a unified profile is created.
9. **Customer 360** → golden fields, both source records, per-field provenance.
10. **Knowledge Graph** → customer + record nodes, duplicate edges; **Audit
    Logs** → every operation above; the dashboard now reflects all of it.

CLI alternative (API only): `python scripts/demo_matching.py` from `backend/`
while the server runs. It uploads both exports (safe to re-run), executes
matching, prints explanations and proves idempotence.

## 10. Testing

**Backend** (225 tests — engine, ingestion, API, migration and Stage 5 suites;
isolated SQLite at `backend/data-test/`, your dev data is never touched):

```bash
cd backend
source .venv/bin/activate     # Windows: .\.venv\Scripts\Activate.ps1
python -m pytest              # full suite
python -m pytest tests/test_matching.py -v   # single file
```

**Frontend** (type-check + production build; there is no runtime test suite yet):

```bash
cd frontend
npx tsc -b        # TypeScript project check
npm run build     # tsc -b && vite build
```

**CI:** GitHub Actions (`.github/workflows/ci.yml`) runs the backend pytest
suite and the frontend type-check + production build on every push/PR to
`main`. A green CI run means both checks passed on clean machines.

## 11. Limitations and future scope

**Known limitations (deliberate, documented):**

- Thresholds (0.90 / 0.65) are prototype values, not statistically calibrated.
- Blocking trades recall for efficiency: pairs sharing no blocking key at all
  are never compared; blocks above 50 records are skipped.
- Identical tax ids with dissimilar names can fall below the review cutoff —
  a candidate rule for future tuning.
- No authentication/authorization; the reviewer name is taken from the client.
- CSV export of unified customers and sales insights on the graph are roadmap
  items not yet built.
- SQLite is the prototype database; `TRUSTGRAPH_DATABASE_URL` switches to
  PostgreSQL but the migration helpers are SQLite-flavoured.
- The frontend has no automated test suite (CI covers types + build only).

**Future scope:**

- CSV export endpoint + button for unified customers (Stage 4 roadmap item).
- Sales insights overlaid on the knowledge graph (Stage 7 roadmap item).
- Threshold calibration on labelled data; blocked-pair recall reporting.
- Authentication, roles and multi-user review queues.
- PostgreSQL deployment profile (Docker Compose) with Alembic migrations.
- Frontend component tests (Vitest/Testing Library) and Playwright E2E for the
  demo workflow.

---

*Every company in `backend/sample_data/` is fictional. Matching is deterministic
by design — no LLM, no external API, no randomness anywhere in the pipeline.*
