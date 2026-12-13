# TrustGraph — Reference-Image Dashboard Redesign

**Delivered:** 13 December 2026. This pass replicates the attached
"C-Suite KPI Insights" reference image inside the existing working
application: same 4 + 4 + 2 composition, same midnight-navy background with
teal/purple ambient lighting, same glass-like KPI cards with colorful icon
tiles, same gradient area chart and purple bars + semicircular gauge —
populated exclusively with real TrustGraph metrics.

No backend, database, matching-engine or API-contract change was made.
All routes, features and integrations keep working; the dashboard simply
renders the same `/api/stats/overview` aggregates in the reference layout.

## Verified (all executed, not assumed)

| Check | Result |
| --- | --- |
| Frontend `tsc -b` + `vite build` | **pass** |
| Backend test suite (`python -m pytest`) | **225 passed** |
| Live API through the Vite proxy (`/api/health`, `/api/stats/overview`, `/api/imports`, `/api/matching/summary`, `/api/reviews/queue`, `/api/profiles`, `/api/graph`, `/api/audit/events`, `/api/config`) | **all 200** |
| Visual check of every route at 1536×1024 | pass (dark midnight theme) |
| Light theme still switchable and rendering correctly | pass |
| Mobile 390 px viewport | pass — single column, `scrollWidth == viewport`, both charts render |

## Dashboard → reference mapping (all numbers real, from GET /api/stats/overview)

| Reference element | TrustGraph equivalent |
| --- | --- |
| "C-Suite KPI Insights" heading | "TrustGraph KPI Insights" heading |
| Revenue | **Source Records** (`source_records`) |
| Profit Margin | **Unified Customers** (`unified_customers`) |
| Customer Satisfaction | **Match Candidates** (`candidates_total`) |
| Net Promoter Score | **Pending Reviews** (`pending_reviews`) |
| Supply Chain Efficiency | **Import Batches** (`import_batches`) |
| Cost Savings | **Data Quality** (`valid_records / source_records`, computed) |
| Sales Growth | **Auto-Match Rate** (`auto_match_candidates / candidates_total`, computed) |
| Operating Cash Flow | **Completed Reviews** (`completed_reviews`) |
| Left analytics card (gradient area chart) | **Data Growth** — cumulative valid records per import batch (`growth_series`) |
| Right analytics card (purple bars + gauge) | **Matching Outcomes** — candidates by decision status (`candidates_by_decision_status`) + gauge: share of candidates resolved (`completed_reviews / candidates_total`, computed) |

Icon tile colors follow the reference palette: turquoise, magenta, golden
yellow, purple, orange, cyan, teal, amber. The 43% gauge value in the demo
database is computed live from stored decisions — nothing is hardcoded.

## Files modified (frontend only)

- `frontend/src/styles/tokens.css` — dark theme reworked to the midnight
  palette (deep navy base, translucent "glass" surfaces, teal-led primary,
  chart tokens, ambient-lighting tokens). Light theme untouched.
- `frontend/src/styles/global.css` — fixed-attachment ambient background
  (teal glow top-right, purple glow bottom-left, dark theme only); KPI cards
  rebuilt to the reference anatomy (icon + label row, large value, 16px
  radius, 4-column grid); new `.dash-title`, `.analytics-grid`, `.panel`,
  outcome and gauge styles; glass topbar; mobile fixes for the panels.
- `frontend/src/components/ui/primitives.tsx` — `MetricCard` restructured to
  the reference tile (accent now paints the icon tile background).
- `frontend/src/components/dashboard/SemiGauge.tsx` — **new**: pure-SVG
  semicircular gauge (orange→yellow gradient arc, needle, large value).
- `frontend/src/pages/DashboardPage.tsx` — rewritten to the exact reference
  composition (heading, 4+4 KPI tiles, two analytics panels). Honest empty
  states remain for an empty database; percentages are computed from the API
  aggregates.
- `frontend/src/hooks/theme.tsx` — dark is now the default theme preference;
  added `track`/`needle` resolved colors for the gauge.
- `frontend/index.html` — pre-paint boot script defaults to dark;
  `theme-color` meta updated.
- `frontend/src/components/layout/AppLayout.tsx` — breadcrumb title for `/`
  ("KPI Insights"). No structural change.

## Files intentionally unchanged

- Everything under `backend/` and `backend-stage2-backup/` — untouched.
- `frontend/src/App.tsx` — routing identical, all routes preserved.
- `frontend/src/components/dashboard/IntelligenceGlobe.tsx` — no longer
  imported by the dashboard (the reference layout has no globe panel); the
  file is kept for reference and is tree-shaken from the production bundle.

## Run it

```powershell
# Backend (from TrustGraph\backend)
python -m uvicorn app.main:app --reload --port 8000

# Frontend (from TrustGraph\frontend)
npm install        # first time only
npm run dev        # http://localhost:5173  (proxies /api → :8000)
npm run build      # production build → dist/
```

The theme switcher (sun/moon/monitor in the top bar) still works: dark is
the default, light and system preferences remain available and persist in
`localStorage`.
