# TrustGraph — Backend

Explainable customer knowledge graph for trustworthy, high-velocity hybrid B2B
sales. CODERED'26 — Track PS01 (Customer Knowledge Graph), Team QuadCore313.

**Current status — Stage 2 complete:**

| Stage | Scope | Status |
| --- | --- | --- |
| 1 | FastAPI skeleton, database bootstrap, `/api/health` | Done |
| 2 | CSV/JSON ingestion: preview, validation, normalization, persistence, history, errors, audit | **Done** |
| 3 | Deterministic match engine (RapidFuzz + weighted scoring + explanations) | Next |
| 4 | Review queue, unified profiles, audit trail UI, CSV export | Planned |
| 5 | React + Vite frontend shell | Planned |
| 6 | Frontend pages (upload, review, profile, history) | Planned |
| 7 | Graph view + sales insights | Planned |
| 8 | Demo data pack, full test pass, README polish | Planned |

**Product rule:** every customer row in TrustGraph comes from a file the user
actually uploaded. No seeded demo data, no mocked APIs, no invented numbers.

---

## 1. Tech stack

| Layer | Choice |
| --- | --- |
| API | FastAPI + Pydantic v2 |
| Database | SQLAlchemy 2.x over SQLite now; PostgreSQL later via `TRUSTGRAPH_DATABASE_URL` |
| Parsing | Python standard library (`csv`, `json`) |
| Matching (Stage 3) | RapidFuzz — deterministic, no LLM |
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
| `CORS_ORIGINS` | `localhost:5173` | Vite dev server for Stage 5+ |
| `MAX_UPLOAD_SIZE_MB` | `10` | Upload limit enforced before parsing |
| `ALLOWED_UPLOAD_EXTENSIONS` | `.csv`, `.json` | Anything else is rejected with `INVALID_FILE_TYPE` |
| `MATCH_WEIGHTS` | name 0.30 / address 0.25 / phone 0.25 / tax_id 0.20 | Used by the Stage 3 engine |
| `AUTO_MERGE_THRESHOLD` | `0.90` | Auto-merge cutoff (Stage 3) |
| `REVIEW_THRESHOLD` | `0.65` | Human-review cutoff (Stage 3) |

**Database reset:** stop the server and delete `backend/data/trustgraph.db`;
tables are recreated on the next start.

## 4. REST API (Stage 2)

| Method & path | Purpose | Success | Main errors |
| --- | --- | --- | --- |
| `POST /api/imports/preview` | Validate a file, show column mapping + normalized preview. **Nothing is saved.** | 200 | 400 `INVALID_FILE_TYPE`, `EMPTY_FILE`, `FILE_TOO_LARGE`, `INVALID_ENCODING`, `MALFORMED_CSV`, `MALFORMED_JSON`, `INVALID_JSON_STRUCTURE`, `MISSING_REQUIRED_COLUMN`, `NO_RECORDS` |
| `POST /api/imports/upload` | Full pipeline: validate → normalize → persist batch + records + audit event | 201 | same as preview, plus 409 `DUPLICATE_BATCH` |
| `GET /api/imports` | Import history, newest first (`limit`, `offset`) | 200 | — |
| `GET /api/imports/{batch_identifier}` | One batch: stats, timing, metadata (content hash, column mapping) | 200 | 404 `NOT_FOUND` |
| `GET /api/imports/{batch_identifier}/records` | Stored rows: raw `original_data` + normalized fields side by side | 200 | 404 |
| `GET /api/imports/{batch_identifier}/errors` | Failed rows with their validation errors | 200 | 404 |

Every response uses one envelope:

```json
{ "success": true, "message": "...", "data": { ... } }
```

Every 4xx/5xx response uses:

```json
{ "success": false, "error": { "code": "DUPLICATE_BATCH", "message": "...", "details": { } } }
```

### Try it from Swagger (no code)

1. Open <http://localhost:8000/docs> → `POST /api/imports/preview` → **Try it out**.
2. Choose `sample_data/sample_customers.csv` (optional `source_name`).
3. Execute → you get the mapping, per-row normalized values and warnings; the
   database stays empty.
4. Repeat on `POST /api/imports/upload` → 201, batch created. Re-executing the
   same upload returns 409 `DUPLICATE_BATCH`.
5. `GET /api/imports/{batch_identifier}/records` shows raw and normalized data
   side by side — the field-provenance view used by the Stage 6 UI.

Or from PowerShell:

```powershell
curl.exe -X POST "http://localhost:8000/api/imports/upload" `
  -F "file=@sample_data/sample_customers.csv" `
  -F "source_name=CRM Export"
```

## 5. Ingestion pipeline rules

**Column mapping.** Headers are canonicalized (`"GSTIN "` → `gstin`,
`"Tax ID"` → `tax_id`) and matched against aliases, in priority order:

| Canonical field | Accepted aliases |
| --- | --- |
| `company_name` (required) | company_name, company, organization, organisation, business_name, account_name |
| `address` | address, registered_address, location, company_address |
| `phone` | phone, telephone, contact_number, mobile |
| `tax_id` | tax_id, gstin, gst_number, tax_identifier |
| `email` | email, company_email, contact_email |
| `website` | website, domain, company_website |

Unmapped columns are not lost: they are preserved inside the record's
`original_data`. A column named `record_id`, `source_id`, `customer_id`,
`account_id` or `id` becomes the record's `source_record_identifier`; otherwise
a deterministic ID is generated (`IMP-<hash12>-R00001`).

**Normalization** (`app/services/normalization.py`) — deterministic, unit-tested,
never destructive (original values are always kept):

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
  stored with `validation_status="failed"` and the reason, visible on the
  errors endpoint. Nothing is silently dropped.

**Duplicate protection.** `batch_identifier = IMP-<first 12 hex of SHA-256>`.
Uploading byte-identical content again — even under a different filename — is
rejected with 409 `DUPLICATE_BATCH`.

**Transactions.** One import = one transaction: batch row, all record rows and
the audit event commit together or not at all.

## 6. Testing

```powershell
cd TrustGraph\backend
.\.venv\Scripts\Activate.ps1
python -m pytest
```

- 97 tests, all against a real (isolated) SQLite database — no mocks.
- Tests use their own database at `backend/data-test/trustgraph.db`
  (redirected in `tests/conftest.py`); your development data in
  `backend/data/` is never touched.
- All payload companies/people/tax IDs are fictional (`tests/sample_payloads.py`).
- Single file: `python -m pytest tests/test_ingestion.py -v`.

## 7. Project structure

```
backend/
├── app/
│   ├── api/
│   │   └── imports.py        # /api/imports/* endpoints
│   ├── services/
│   │   ├── normalization.py  # deterministic field normalizers
│   │   └── ingestion.py      # validate → parse → map → normalize → persist
│   ├── tests/                # (Stage 1 leftover, unused - safe to delete)
│   ├── config.py             # all tunables in one place
│   ├── database.py           # engine, sessions, Base, init_db
│   ├── main.py               # app, CORS, error envelope, /api/health
│   ├── models.py             # the 7 ORM tables
│   └── schemas.py            # Pydantic response models
├── data/                     # SQLite dev database (auto-created, gitignored)
├── data-test/                # SQLite test database (auto-created, gitignored)
├── sample_data/              # runnable example files
├── tests/                    # pytest suite (Stage 2)
│   ├── conftest.py
│   ├── sample_payloads.py
│   ├── test_normalization.py
│   ├── test_ingestion.py
│   └── test_api_imports.py
├── pytest.ini
└── requirements.txt
```

## 8. Scope honesty

Working today: ingestion, normalization, validation, persistence, history,
error surfacing, audit events. Not yet in the codebase (do not claim otherwise
in the pitch): match engine, review queue, unified profiles, graph view,
CSV export, Neo4j, Gemini. Stage 1–2 claims on the Round 1 slides are
supported by runnable code and 97 passing tests.
