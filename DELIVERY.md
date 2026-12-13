# TrustGraph — Delivery Manifest (Stage 5 complete application)

**Delivered:** 12 December 2026 · re-verified in a clean Linux checkout
(Python 3.12, Node 24). Nothing outside `backend/` and `frontend/` was touched
by the Stage 5 delivery; no backups were deleted. See the root `README.md` for
the permanent, portable project documentation — this file is the historical
Stage 5 delivery manifest.

## What is verified

| Check | Result |
| --- | --- |
| Full backend test suite (`python -m pytest`) | **225 passed** (188 existing + 37 new Stage 5 tests) |
| Frontend type-check + production build (`npm run build`) | clean (tsc + Vite) |
| Live end-to-end workflow (uvicorn + real HTTP, 24 checks) | **all passed** — upload → duplicate-409 → preview → matching run → explainability → review queue → accept/merge → provenance → duplicate-decision-409 → reject → keep-separate → re-run preservation → graph → audit → stats → config |
| Vite dev proxy (`/api` → :8000) | verified serving app + proxied API |

## Files created (backend)

- `backend/app/api/reviews.py` — review queue + decision endpoints
- `backend/app/api/profiles.py` — unified profile list + Customer 360 detail
- `backend/app/api/audit.py` — audit trail queries
- `backend/app/api/graph.py` — knowledge-graph nodes/edges
- `backend/app/api/stats.py` — dashboard aggregates
- `backend/app/api/config.py` — read-only configuration
- `backend/app/services/review.py` — decision recording, duplicate protection, audit
- `backend/app/services/profiles.py` — golden-record builder + merge service
- `backend/tests/test_stage5_reviews.py` — 13 tests
- `backend/tests/test_stage5_profiles.py` — 13 tests
- `backend/tests/test_stage5_stats_graph_audit.py` — 11 tests

## Files created (frontend — greenfield; `frontend/src` was empty)

- Toolchain: `package.json`, `package-lock.json`, `vite.config.ts`,
  `tsconfig.json`, `tsconfig.app.json`, `tsconfig.node.json`, `index.html`,
  `src/vite-env.d.ts`
- Shell: `src/main.tsx`, `src/App.tsx`,
  `src/components/layout/AppLayout.tsx`, `src/components/layout/icons.tsx`
- Design system: `src/styles/tokens.css`, `src/styles/global.css`
- API layer: `src/api/client.ts`, `src/api/services.ts`, `src/types/api.ts`,
  `src/hooks/useApi.ts`, `src/hooks/toast.ts`
- UI kit: `src/components/ui/primitives.tsx`
- Matching views: `src/components/matching/CandidateDetailPanel.tsx`
- Pages: `src/pages/DashboardPage.tsx`, `DataSourcesPage.tsx`,
  `MatchingPage.tsx`, `ReviewQueuePage.tsx`, `ProfileListPage.tsx`,
  `ProfileDetailPage.tsx`, `GraphPage.tsx`, `AuditPage.tsx`,
  `SettingsPage.tsx`

## Files modified

- `backend/app/main.py` — registered six new routers (additive)
- `backend/app/schemas.py` — appended Stage 5 response/request schemas
- `backend/tests/test_stage4_migration.py` — **replaced** the 28-line stub
  (1 test) with the full 16-test Stage 4 Part 1 suite that was written and
  verified earlier but never applied locally; the fresh-DB assertions were
  adapted to accept the unique guarantees as constraints *or* indexes (the
  local models declare UniqueConstraint). Coverage is a strict superset of
  the stub.
- `backend/README.md` — status table + Stage 5 API section (documentation)

## Files removed

- `backend/app/tests/__init__.py` (+ empty `app/tests/` package) — stray
  empty package, the documented Stage 4 Part 2 cleanup item; nothing imported it.

## Dependencies added

- Backend: none (fastapi, SQLAlchemy, rapidfuzz, pydantic already in `requirements.txt`)
- Frontend: `react`, `react-dom`, `react-router-dom`, `recharts`,
  `@xyflow/react` + dev toolchain (`vite`, `typescript`,
  `@vitejs/plugin-react`, `@types/react`, `@types/react-dom`)

## Database changes

- **None.** All Stage 4 tables/columns/indexes from Part 1 are used as-is.
  Existing databases (including `backend/data/trustgraph.db`) migrate
  automatically on the next server start via the idempotent `init_db()`
  migration — verified on the dev database during this delivery.

## Matching engine

- **Unchanged.** Weights (0.30/0.25/0.25/0.20), renormalization, safety rules
  (CONFLICTING_TAX_ID, SINGLE_FIELD_EVIDENCE), thresholds (0.90 / 0.65) and
  the refresh policy are consumed as-is. The deferred-preservation fix
  (decided candidates survive re-runs) was already present in the local
  `matching.py` and is covered by tests.
- The frontend never recalculates scores; every displayed number comes from
  the API.

## Not implemented (explicit remaining gaps)

- CSV export of unified customers (roadmap Stage 4 item) — endpoint + button
  not built.
- Sales insights on the graph (roadmap Stage 7 item).
- Settings are read-only by design; no authentication (per project rules).

## Safe to remove (needs your approval — nothing was deleted automatically)

- `backend-stage2-backup/` — Stage 2 snapshot; `backend/` supersedes it.
  (Rule: keep — it is one of your backups. Listed only for completeness.)
- `frontend/dist/` — rebuildable via `npm run build` (excluded from the
  deliverable zip anyway).

## How to run (portable — Linux, macOS, Windows)

Prerequisites: Python 3.12+, Node.js 20+, npm 9+.

```bash
# Backend (from TrustGraph/backend)
python -m venv .venv
source .venv/bin/activate        # Windows PowerShell: .\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m uvicorn app.main:app --reload --port 8000

# Frontend (second terminal, from TrustGraph/frontend)
npm install                      # or: npm ci (package-lock.json is committed)
npm run dev                      # open http://localhost:5173
```

The Vite dev server proxies `/api` to `http://localhost:8000`; the backend
already allows the dev origin in CORS. Swagger UI is at
<http://localhost:8000/docs>.

Tests (portable — the test database goes to `backend/data-test/`, never your
dev data):

```bash
cd backend && python -m pytest        # 225 tests
cd frontend && npx tsc -b && npm run build
```

Production build: `npm run build` → static files in `frontend/dist/`
(set `VITE_API_BASE_URL` when the API is not behind the same origin — see
`frontend/.env.example`).

## 10-minute demo script (uses only real sample data)

1. Open `http://localhost:5173` — dashboard shows honest empty states.
2. **Data Sources** → upload `backend/sample_data/matching_crm_export.csv`,
   review the mapping/preview, confirm → 9 records.
3. Upload `matching_erp_export.csv` (change source name to "ERP").
4. Try re-uploading the same file → friendly duplicate-protection error.
5. **Matching Workspace** → Run matching engine → 8 pairs evaluated,
   4 auto match, 3 review, 1 kept separate.
6. Click any candidate → evidence table shows similarity × weight =
   contribution per field, safety rules and the engine explanation.
7. **Review Queue** → Pending tab → open the Zenith Metals pair
   (conflicting tax IDs) → **Reject match** with a note.
8. Open the Nimbus pair → **Accept match** → confirm → toast links to the
   new unified profile.
9. **Customer 360** → profile shows both source records, golden fields and
   per-field provenance (selection reasons, all values, conflicts).
10. **Knowledge Graph** → the customer with its two records and the stored
    duplicate links; click nodes, search, open Customer 360 from the panel.
11. **Audit Logs** → import, matching, decision and merge events with
    details; filter by entity type.
12. Back to **Overview** → all statistics reflect the operations above
    (18 records, 1 unified customer, 3 completed reviews, growth chart).
