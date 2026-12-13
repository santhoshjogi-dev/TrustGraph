# TrustGraph — Backend

Explainable customer knowledge graph for trustworthy, high-velocity hybrid B2B
sales. CODERED'26 — Track PS01 (Customer Knowledge Graph), Team QuadCore313.

**Current status — Stage 5 complete (full application):**

| Stage | Scope | Status |
| --- | --- | --- |
| 1 | FastAPI skeleton, database bootstrap, `/api/health` | Done |
| 2 | CSV/JSON ingestion: preview, validation, normalization, persistence, history, errors, audit | Done |
| 3 | Deterministic match engine: blocking, weighted scoring, safety rules, explainable candidates | **Done** |
| 4 | Review queue, unified profiles, provenance, audit API (CSV export pending) | **Done** |
| 5 | React + Vite frontend shell | **Done** |
| 6 | Frontend pages (dashboard, upload, matching, review, profile, audit, settings) | **Done** |
| 7 | Graph view (sales insights pending) | **Done** |
| 8 | Demo data pack, full test pass, README polish | Demo data shipped; polish ongoing |

**Product rules:** every customer row comes from a file the user actually
uploaded; every match is deterministic (no LLM, no external API, no random
scores) and every decision is explainable down to
`similarity × weight = contribution` per field.

---

## 1. Tech stack

| Layer | Choice |
| --- | --- |
| API | FastAPI + Pydantic v2 |
| Database | SQLAlchemy 2.x over SQLite now; PostgreSQL later via `TRUSTGRAPH_DATABASE_URL` |
| Parsing | Python standard library (`csv`, `json`) |
| Matching | RapidFuzz `token_sort_ratio` + deterministic rules — no LLM |
| Tests | Pytest + FastAPI TestClient (httpx) |

## 2. Quick start (PowerShell)

```powershell
cd TrustGraph\backend

# one-time setup
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

# start the API
python -m uvicorn app.main:app --reload --port 8000
```

Then open:

- Swagger UI: <http://localhost:8000/docs>
- Health: <http://localhost:8000/api/health> →
  `{"status":"ok","service":"TrustGraph API","version":"0.1.0","database":"connected"}`

## 3. Configuration (`app/config.py`)

| Setting | Default | Meaning |
| --- | --- | --- |
| `TRUSTGRAPH_DATA_DIR` | `backend/data` | Folder for the SQLite file (created automatically) |
| `TRUSTGRAPH_DATABASE_URL` | `sqlite:///<data dir>/trustgraph.db` | Override to switch to PostgreSQL — no code changes needed |
| `MAX_UPLOAD_SIZE_MB` | `10` | Upload limit enforced before parsing |
| `ALLOWED_UPLOAD_EXTENSIONS` | `.csv`, `.json` | Anything else is rejected with `INVALID_FILE_TYPE` |
| `MATCH_WEIGHTS` | name 0.30 / address 0.25 / phone 0.25 / tax_id 0.20 | Weighted scoring model |
| `AUTO_MERGE_THRESHOLD` | `0.90` | Auto-merge cutoff (safety rules still apply) |
| `REVIEW_THRESHOLD` | `0.65` | Human-review cutoff |

**Database reset:** stop the server and delete `backend/data/trustgraph.db`;
tables are recreated on the next start. A database created under Stage 2 is
migrated automatically on startup (missing Stage 3 columns are added via
`ALTER TABLE` and the unique pair index is created) — no reset needed.

## 4. REST API

### Imports (Stage 2)

| Method & path | Purpose | Success | Main errors |
| --- | --- | --- | --- |
| `POST /api/imports/preview` | Validate a file, show column mapping + normalized preview. **Nothing is saved.** | 200 | 400 `INVALID_FILE_TYPE`, `EMPTY_FILE`, `FILE_TOO_LARGE`, `INVALID_ENCODING`, `MALFORMED_CSV`, `MALFORMED_JSON`, `INVALID_JSON_STRUCTURE`, `MISSING_REQUIRED_COLUMN`, `NO_RECORDS` |
| `POST /api/imports/upload` | Full pipeline: validate → normalize → persist batch + records + audit event | 201 | same as preview, plus 409 `DUPLICATE_BATCH` |
| `GET /api/imports` | Import history, newest first (`limit`, `offset`) | 200 | — |
| `GET /api/imports/{batch_identifier}` | One batch: stats, timing, metadata (content hash, column mapping) | 200 | 404 `NOT_FOUND` |
| `GET /api/imports/{batch_identifier}/records` | Stored rows: raw `original_data` + normalized fields side by side | 200 | 404 |
| `GET /api/imports/{batch_identifier}/errors` | Failed rows with their validation errors | 200 | 404 |

### Matching (Stage 3)

| Method & path | Purpose | Success | Main errors |
| --- | --- | --- | --- |
| `POST /api/matching/run` | Execute the engine over all valid stored records; optional body `{"batch_identifiers": ["IMP-..."]}` to restrict the run | 200 | 404 `BATCH_NOT_FOUND` |
| `GET /api/matching/candidates` | Saved pairs, paginated; filters `band`, `recommended_action`, `decision_status`, `batch_identifier` | 200 | — |
| `GET /api/matching/candidates/{candidate_id}` | Full pair detail: both records (raw + normalized), per-field evidence, rule results, explanation | 200 | 404 `NOT_FOUND` |
| `GET /api/matching/summary` | Counts by band / action / decision status + last run + weights + thresholds | 200 | — |

### Review queue, profiles, graph, audit, stats, config (Stage 5)

| Method & path | Purpose | Success | Main errors |
| --- | --- | --- | --- |
| `GET /api/reviews/queue` | Candidate pairs for human review; default `decision_status=pending`, optional `band`, `batch_identifier` | 200 | — |
| `POST /api/reviews/candidates/{id}/decision` | Record ONE decision: `merged` (accept & merge), `not_same` (reject), `needs_more_info` (keep separate); body `{decision, reviewer, reason?}` | 201 | 404 `NOT_FOUND`, 409 `DECISION_ALREADY_RECORDED`, 400 `INVALID_DECISION` / `REVIEWER_REQUIRED` |
| `GET /api/profiles` | Unified customers, newest activity first; `status` (active/superseded/all), name search `q` | 200 | — |
| `GET /api/profiles/{profile_id}` | Full Customer 360: golden fields, members, per-field provenance (all values + conflicts), audit history | 200 | 404 `NOT_FOUND` |
| `GET /api/audit/events` | Append-only audit trail; filters `entity_type`, `action`, `entity_id`, free-text `q` | 200 | — |
| `GET /api/graph` | Nodes (unified customers + member records) and edges (memberships + stored candidate pairs); `include_records`, `customer_id` | 200 | — |
| `GET /api/stats/overview` | Dashboard aggregates computed from real rows: counts, bands, decisions, import/matching activity, growth series, last run | 200 | — |
| `GET /api/config` | Read-only configuration: weights, thresholds, upload limits, blocking parameters, decision vocabulary | 200 | — |

Review decisions and merges live in `app/services/review.py` and
`app/services/profiles.py`. Decisions are final (one per candidate, enforced
by `uq_review_decisions_candidate`), accepted matches merge records into
unified profiles (profiles merge by survivor = older id, absorbed profile is
marked `superseded`, never deleted), and re-running matching preserves every
recorded decision (`candidates_preserved`).

Every response uses one envelope:

```json
{ "success": true, "message": "...", "data": { ... } }
```

Every 4xx/5xx response uses:

```json
{ "success": false, "error": { "code": "BATCH_NOT_FOUND", "message": "...", "details": { } } }
```

## 5. Matching engine (`app/services/matching.py`)

**Deterministic only.** No LLM, no Gemini, no external API, no randomness:
the same database content always produces the same pairs, scores and
explanations.

**Pipeline:** load valid records → blocking → candidate pairs → weighted
scoring → safety rules → confidence band → persist candidates + evidence +
run statistics (one transaction) → audit event.

**Blocking (scalable, not all-pairs).** Records become candidates only when
they share at least one blocking key: the exact normalized tax id, the exact
normalized phone, any company-name token, or the first 4 characters of the
normalized name (catches spelling variants like sunrise/sunrize). Blocks
larger than 50 records are skipped deterministically — the documented
recall/efficiency trade-off. Unrelated records are never compared.

**Weighted scoring.** Weights: company_name 0.30, address 0.25, phone 0.25,
tax_id 0.20. Names and addresses use RapidFuzz `token_sort_ratio` on the
normalized values; phone and tax id are identifiers — exact match after
normalization scores 1.0, anything else 0.0.

**Missing fields and renormalization.** A field missing on either side is
excluded from scoring and its weight removed from the denominator:

```
Company name: 0.93 × 0.30 = 0.279
Address:      0.90 × 0.25 = 0.225
Phone:        1.00 × 0.25 = 0.250
Tax ID:       missing on one side -> excluded

Available weight = 0.80
Renormalized score = (0.279 + 0.225 + 0.250) / 0.80 = 0.9425
```

Two missing values are never treated as a match, and a missing tax id can
never count as a positive signal. (Illustrative example — see the tests for
real, executed numbers.)

**Confidence bands (prototype thresholds, not statistically calibrated):**

| Score | Band | Recommended action |
| --- | --- | --- |
| >= 0.90 | `auto_match` | `auto_merge` — only if every safety rule passes |
| 0.65 – 0.90 | `review` | `human_review` |
| < 0.65 | `keep_separate` | counted in run stats, **not** stored as a candidate |

**Safety rules — a high score NEVER overrides them:**

1. `CONFLICTING_TAX_ID` — both tax ids present but different. Automatic
   merging is forbidden regardless of the score; the pair goes to human
   review. (With the initial weights a conflicting tax id also caps the score
   at 0.80, so the rule is defense in depth: it keeps the guarantee even if
   the weights are tuned later.)
2. `SINGLE_FIELD_EVIDENCE` — a score resting on fewer than two compared
   fields (e.g. identical names with everything else missing) can never
   auto-merge. Company-name similarity alone never triggers an automatic
   merge.

**Explainability.** Every stored candidate carries the overall score, band,
recommended action, per-field evidence rows (similarity, weight, weighted
contribution, method, detail), missing fields, conflicting fields, safety
flags and a human-readable multi-line explanation — visible in Swagger via
`GET /api/matching/candidates/{id}`.

**Repeat runs are safe and idempotent.** Pairs are canonicalized
(`record A = lower id`) and protected by the unique index
`uq_match_candidates_pair`. Re-running refreshes pending candidates in place
(new score + fresh evidence + run id), never touches candidates that already
carry a human review decision, never deletes anything, and reports
`created / refreshed / preserved` counts per run.

## 6. Ingestion rules (Stage 2, unchanged)

**Column mapping.** Headers are canonicalized (`"GSTIN "` → `gstin`) and
matched against aliases, in priority order:

| Canonical field | Accepted aliases |
| --- | --- |
| `company_name` (required) | company_name, company, organization, organisation, business_name, account_name |
| `address` | address, registered_address, location, company_address |
| `phone` | phone, telephone, contact_number, mobile |
| `tax_id` | tax_id, gstin, gst_number, tax_identifier |
| `email` | email, company_email, contact_email |
| `website` | website, domain, company_website |

Unmapped columns are preserved inside `original_data`. A column named
`record_id`, `source_id`, `customer_id`, `account_id` or `id` becomes the
record's `source_record_identifier`; otherwise a deterministic ID is
generated (`IMP-<hash12>-R00001`).

**Normalization** (`app/services/normalization.py`) — deterministic,
unit-tested, never destructive (originals are always kept):

- company name: lowercase, punctuation → space, collapse whitespace, drop legal
  suffixes (Pvt Ltd, Private Limited, Ltd, Incorporated, Inc, LLP, LLC, …)
- address: lowercase, punctuation → space, keep house numbers and postal codes
- phone: digits only, keep leading `+`/country code, first number if the cell
  contains several
- tax id: uppercase, remove spaces/hyphens (GSTIN-safe)
- email: lowercase/trim; values without `@` are not treated as emails
- website: strip scheme/path/query/port and `www.` → bare domain

**Error model.**

- *Batch-level* problems (bad type, too big, empty, non-UTF-8, malformed JSON,
  no company column, zero rows) → HTTP 400 (409 for duplicates), **nothing is
  written to the database**.
- *Record-level* problems (missing company name in one row, duplicate row, row
  with more fields than the header) → the import still succeeds; the row is
  stored with `validation_status="failed"` and the reason. Failed records
  never enter matching.

**Duplicate protection.** `batch_identifier = IMP-<first 12 hex of SHA-256>`.
Uploading byte-identical content again — even under a different filename — is
rejected with 409 `DUPLICATE_BATCH`. Cross-batch duplicates are exactly what
the match engine detects.

**Transactions.** One import = one transaction; one matching run = one
transaction.

## 7. Testing

```powershell
cd TrustGraph\backend
.\.venv\Scripts\Activate.ps1
python -m pytest
```

- 172 tests: 97 from Stages 1–2 (untouched) + 75 new Stage 3 tests — all
  against a real (isolated) SQLite database, no mocks.
- Tests use their own database at `backend/data-test/trustgraph.db`
  (redirected in `tests/conftest.py`); your development data in
  `backend/data/` is never touched.
- Single file: `python -m pytest tests/test_matching.py -v`.
- The synthetic matching dataset (18 fictional records in two "CRM"/"ERP"
  exports) and its EXPECTED outcomes live in `tests/matching_fixtures.py`;
  the engine contains no dataset knowledge and no hardcoded results.

## 8. Demo for judges

With the server running:

```powershell
cd TrustGraph\backend
.\.venv\Scripts\Activate.ps1
python scripts\demo_matching.py
```

The script uploads the two fictional exports (safe to re-run — duplicate
protection returns 409 and is skipped), runs matching, prints the run
statistics and the candidates per confidence band, prints one full
"why matched" and one "why not auto-merged" explanation, then re-runs
matching to prove idempotence (`created=0 refreshed=7 preserved=0`).

Or step by step in Swagger (<http://localhost:8000/docs>):

1. `POST /api/imports/upload` with `sample_data/matching_crm_export.csv`
   (source_name "Demo CRM"), then `matching_erp_export.csv` ("Demo ERP").
2. `POST /api/matching/run` with body `{}` → run statistics.
3. `GET /api/matching/candidates?band=review` → pairs a human must confirm,
   including the conflicting-tax-id pair.
4. `GET /api/matching/candidates/{id}` → per-field evidence and the full
   explanation for any pair.
5. `GET /api/matching/summary` → counts by band/action + last run.
6. Re-execute `POST /api/matching/run` → `candidates_created: 0`,
   `candidates_refreshed: 7` — repeatable by design.

**SQLite persistence check (PowerShell):**

```powershell
python -c "import sqlite3; c = sqlite3.connect('data/trustgraph.db'); print('candidates:', c.execute('SELECT COUNT(*) FROM match_candidates').fetchone()[0]); print('runs:', c.execute('SELECT COUNT(*) FROM match_runs').fetchone()[0]); print('evidence:', c.execute('SELECT COUNT(*) FROM match_evidence').fetchone()[0])"
```

Restart the server and call `GET /api/matching/summary` — every count is
still there. Matching results are durable.

## 9. Project structure

```
backend/
├── app/
│   ├── api/
│   │   ├── imports.py        # /api/imports/* endpoints (Stage 2 + preview fix)
│   │   └── matching.py       # /api/matching/* endpoints (Stage 3)
│   ├── services/
│   │   ├── normalization.py  # deterministic field normalizers
│   │   ├── ingestion.py      # validate → parse → map → normalize → persist
│   │   └── matching.py       # blocking → scoring → safety rules → persistence
│   ├── tests/                # (Stage 1 leftover, unused - safe to delete)
│   ├── config.py             # all tunables in one place
│   ├── database.py           # engine, sessions, Base, init_db + Stage 3 migration
│   ├── main.py               # app, CORS, error envelope, /api/health
│   ├── models.py             # 8 ORM tables (Stage 3 adds MatchRun, extends MatchCandidate)
│   └── schemas.py            # Pydantic request/response models
├── data/                     # SQLite dev database (auto-created, gitignored)
├── data-test/                # SQLite test database (auto-created, gitignored)
├── sample_data/              # runnable example files (+ matching demo exports)
├── scripts/
│   └── demo_matching.py      # judge demonstration script (Stage 3)
├── tests/                    # pytest suite
│   ├── conftest.py
│   ├── sample_payloads.py
│   ├── matching_fixtures.py  # synthetic 18-record dataset + EXPECTED outcomes
│   ├── test_normalization.py
│   ├── test_ingestion.py
│   ├── test_api_imports.py
│   ├── test_preview_regression.py  # preview/domain consistency regression
│   ├── test_matching.py            # engine: blocking, scoring, bands, persistence
│   └── test_api_matching.py        # /api/matching/* end-to-end
├── pytest.ini
└── requirements.txt
```

## 10. Scope honesty

Working today: ingestion, normalization, validation, persistence, history,
error surfacing, audit events, deterministic matching with blocking, weighted
scoring, missing-field renormalization, safety rules, explainable candidates,
idempotent re-runs. Not yet in the codebase (do not claim otherwise in the
pitch): review queue actions, unified profiles / golden records, graph view,
CSV export, Neo4j, Gemini, authentication. Stage 1–3 claims are supported by
runnable code and 172 passing tests.

Known limitations (documented, by design): thresholds are prototype values,
not statistically calibrated; blocking can miss pairs whose records share no
key at all (recall/efficiency trade-off); identical tax ids with dissimilar
names fall below the review cutoff under the initial weights — a candidate
rule for future tuning; `auto_match` does not physically merge records yet —
merging into unified profiles happens in Stage 4.
