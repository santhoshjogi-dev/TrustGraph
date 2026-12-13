/**
 * Module 3 — Customer Matching Workspace.
 * Runs the REAL backend engine (POST /api/matching/run) and lists the saved
 * candidates with server-side filters, pagination and page-level sorting.
 * The frontend never recalculates scores; every number comes from the API.
 */

import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import {
  getMatchingSummary,
  listBatches,
  listCandidates,
  runMatching,
} from "../api/services";
import { useApi } from "../hooks/useApi";
import { toast } from "../hooks/toast";
import type { MatchCandidateItem } from "../types/api";
import {
  BandBadge,
  Card,
  CardHead,
  DecisionStatusBadge,
  EmptyState,
  ErrorState,
  FlagBadge,
  LoadingBlock,
  ScoreBar,
  Skeleton,
  TablePager,
  formatDateTime,
} from "../components/ui/primitives";
import { CandidateDetailPanel } from "../components/matching/CandidateDetailPanel";
import {
  IconChevronDown,
  IconPlay,
  IconRotate,
  IconSort,
  IconX as IconClose,
} from "../components/layout/icons";

const PAGE_SIZE = 15;

type SortKey = "score" | "band" | "decision" | "created";

const BAND_ORDER: Record<string, number> = { auto_match: 0, review: 1, keep_separate: 2 };
const DECISION_ORDER: Record<string, number> = { pending: 0, auto_merged: 1, rejected: 2, review: 3 };

/** Sortable table header (module scope so its element type stays stable
 * across renders; state comes in via props). */
function SortHeader({
  label,
  sortKey,
  active,
  dir,
  onToggle,
}: {
  label: string;
  sortKey: SortKey;
  active: boolean;
  dir: "asc" | "desc";
  onToggle: (key: SortKey) => void;
}) {
  return (
    <button className="th-sort" onClick={() => onToggle(sortKey)} aria-label={`Sort by ${label}`}>
      {label}
      {active ? (
        <span style={{ display: "inline-flex", transform: dir === "asc" ? "rotate(180deg)" : undefined }}>
          <IconChevronDown size={11} />
        </span>
      ) : (
        <span style={{ display: "inline-flex", opacity: 0.5 }}>
          <IconSort size={11} />
        </span>
      )}
    </button>
  );
}

export function MatchingPage() {
  const [filters, setFilters] = useState<{ band?: string; decision_status?: string; batch?: string }>({});
  const [offset, setOffset] = useState(0);
  const [sort, setSort] = useState<{ key: SortKey; dir: "asc" | "desc" }>({ key: "score", dir: "desc" });
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [running, setRunning] = useState(false);
  const [lastRunMessage, setLastRunMessage] = useState<string | null>(null);

  const candidates = useApi(
    () =>
      listCandidates({
        limit: PAGE_SIZE,
        offset,
        band: filters.band,
        decision_status: filters.decision_status,
        batch_identifier: filters.batch,
      }),
    [offset, filters],
  );
  const summary = useApi(getMatchingSummary, []);
  const batches = useApi(() => listBatches(100), []);

  const sortedCandidates = useMemo(() => {
    const items = [...(candidates.data?.candidates ?? [])];
    items.sort((a, b) => {
      const direction = sort.dir === "asc" ? 1 : -1;
      switch (sort.key) {
        case "score":
          return (a.confidence_score - b.confidence_score) * direction;
        case "band":
          return ((BAND_ORDER[a.band ?? ""] ?? 9) - (BAND_ORDER[b.band ?? ""] ?? 9)) * direction;
        case "decision":
          return ((DECISION_ORDER[a.decision_status] ?? 9) - (DECISION_ORDER[b.decision_status] ?? 9)) * direction;
        case "created":
          return (new Date(a.created_at).getTime() - new Date(b.created_at).getTime()) * direction;
      }
    });
    return items;
  }, [candidates.data, sort]);

  async function startRun(batchIdentifiers?: string[]) {
    setRunning(true);
    setLastRunMessage(null);
    try {
      const run = await runMatching(batchIdentifiers);
      setLastRunMessage(
        `Run ${run.run_identifier}: ${run.pairs_evaluated} pair(s) evaluated → ${run.auto_match_count} auto match, ` +
          `${run.review_count} review, ${run.keep_separate_count} kept separate (${run.candidates_created} created, ` +
          `${run.candidates_refreshed} refreshed, ${run.candidates_preserved} preserved decisions).`,
      );
      toast.success("Matching engine finished");
      candidates.reload();
      summary.reload();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Matching run failed");
    } finally {
      setRunning(false);
    }
  }

  function toggleSort(key: SortKey) {
    setSort((current) =>
      current.key === key ? { key, dir: current.dir === "asc" ? "desc" : "asc" } : { key, dir: "desc" },
    );
  }

  // Hoisted to module scope as <SortHeader>: a component type re-created
  // inside render unmounts/remounts every header button on each state change.
  const sortHeader = (label: string, sortKey: SortKey) => (
    <SortHeader
      label={label}
      sortKey={sortKey}
      active={sort.key === sortKey}
      dir={sort.dir}
      onToggle={toggleSort}
    />
  );

  const activeFilters = filters.band || filters.decision_status || filters.batch;

  return (
    <div>
      <div className="page-header">
        <div>
          <h1 className="page-title">Customer Matching Workspace</h1>
          <div className="page-subtitle">
            Deterministic entity resolution: blocking, weighted scoring (name 0.30 / address 0.25 /
            phone 0.25 / tax_id 0.20) and safety rules — executed by the Python engine, displayed
            here exactly as computed.
          </div>
        </div>
        <div className="page-actions">
          <button className="btn btn-primary" onClick={() => startRun()} disabled={running}>
            {running ? (
              <>
                <span className="spinner" style={{ width: 13, height: 13, borderWidth: 2, margin: 0 }} /> Running engine…
              </>
            ) : (
              <>
                <IconPlay size={14} /> Run matching engine
              </>
            )}
          </button>
        </div>
      </div>

      {lastRunMessage ? (
        <div className="state-success" style={{ display: "flex", gap: 10, alignItems: "flex-start" }}>
          <span style={{ display: "inline-flex", marginTop: 1 }}>
            <IconRotate size={15} />
          </span>
          <span>{lastRunMessage}</span>
        </div>
      ) : null}

      <div className="grid-2 section-gap" style={{ alignItems: "start" }}>
        <Card>
          <CardHead
            title="Last engine run"
            hint={summary.data?.last_run ? formatDateTime(summary.data.last_run.created_at) : "no run yet"}
          />
          <div className="card-pad">
            {summary.loading ? (
              <LoadingBlock />
            ) : summary.data?.last_run ? (
              <div className="kv-grid">
                <StatChip label="Records compared" value={summary.data.last_run.records_compared} />
                <StatChip label="Pairs evaluated" value={summary.data.last_run.pairs_evaluated} />
                <StatChip label="Auto match" value={summary.data.last_run.auto_match_count} color="var(--success)" />
                <StatChip label="Sent to review" value={summary.data.last_run.review_count} color="var(--warning)" />
                <StatChip label="Kept separate" value={summary.data.last_run.keep_separate_count} />
                <StatChip label="Safety blocks" value={summary.data.last_run.safety_block_count} color="var(--danger)" />
                <StatChip label="Candidates created" value={summary.data.last_run.candidates_created} />
                <StatChip label="Decisions preserved" value={summary.data.last_run.candidates_preserved} />
                <StatChip label="Duration" value={`${summary.data.last_run.duration_ms} ms`} />
              </div>
            ) : (
              <EmptyState title="No run yet" hint="Click “Run matching engine” — it is safe to re-run any time." />
            )}
          </div>
        </Card>

        <Card>
          <CardHead title="Engine facts" hint="Read-only values from GET /api/matching/summary" />
          <div className="card-pad">
            {summary.data ? (
              <>
                {Object.entries(summary.data.weights).map(([field, weight]) => (
                  <div className="weight-row" key={field}>
                    <div className="weight-head">
                      <span className="weight-name">{field.replace("_", " ")}</span>
                      <span className="weight-value">
                        {weight.toFixed(2)} · {Math.round(weight * 100)}%
                      </span>
                    </div>
                    <div className="progress">
                      <div className="progress-fill" style={{ width: `${weight * 100}%`, background: "var(--purple)" }} />
                    </div>
                  </div>
                ))}
                <hr className="divider" />
                <div className="kv-grid">
                  <StatChip label="Auto-merge threshold" value={summary.data.thresholds.auto_merge} color="var(--success)" />
                  <StatChip label="Review threshold" value={summary.data.thresholds.review} color="var(--warning)" />
                  <StatChip label="Candidates stored" value={summary.data.saved_candidates.total} />
                </div>
              </>
            ) : (
              <Skeleton height={120} />
            )}
            <div style={{ marginTop: 12, fontSize: 12, color: "var(--text-muted)", lineHeight: 1.5 }}>
              Keep-separate pairs (score &lt; {summary.data?.thresholds.review ?? 0.65}) are counted but
              never stored. Re-running never deletes candidates and never touches decided pairs.
            </div>
          </div>
        </Card>
      </div>

      <Card>
        <CardHead title="Candidate pairs" hint="Click a row to open the full explainability view" />
        <div className="card-pad" style={{ paddingBottom: 0 }}>
          <div className="filter-bar">
            <select
              className="select"
              value={filters.band ?? ""}
              aria-label="Filter by band"
              onChange={(event) => {
                setFilters((current) => ({ ...current, band: event.target.value || undefined }));
                setOffset(0);
              }}
            >
              <option value="">All bands</option>
              <option value="auto_match">Auto match</option>
              <option value="review">Review</option>
            </select>
            <select
              className="select"
              value={filters.decision_status ?? ""}
              aria-label="Filter by decision state"
              onChange={(event) => {
                setFilters((current) => ({ ...current, decision_status: event.target.value || undefined }));
                setOffset(0);
              }}
            >
              <option value="">All decision states</option>
              <option value="pending">Pending</option>
              <option value="auto_merged">Merged</option>
              <option value="rejected">Rejected</option>
              <option value="review">Kept separate</option>
            </select>
            <select
              className="select"
              value={filters.batch ?? ""}
              aria-label="Filter by batch"
              onChange={(event) => {
                setFilters((current) => ({ ...current, batch: event.target.value || undefined }));
                setOffset(0);
              }}
            >
              <option value="">All batches</option>
              {(batches.data?.batches ?? []).map((batch) => (
                <option key={batch.batch_identifier} value={batch.batch_identifier}>
                  {batch.batch_identifier} ({batch.filename})
                </option>
              ))}
            </select>
            {activeFilters ? (
              <button
                className="btn btn-ghost btn-sm"
                onClick={() => {
                  setFilters({});
                  setOffset(0);
                }}
              >
                <IconClose size={13} /> Clear filters
              </button>
            ) : null}
          </div>
        </div>

        {candidates.loading ? (
          <LoadingBlock />
        ) : candidates.error ? (
          <div className="card-pad">
            <ErrorState error={candidates.error} onRetry={candidates.reload} />
          </div>
        ) : candidates.data && candidates.data.candidates.length === 0 ? (
          <EmptyState
            title="No candidates match the current view"
            hint="Run the matching engine or clear the filters. Keep-separate pairs are never stored."
            action={
              <button className="btn btn-primary btn-sm" onClick={() => startRun()} disabled={running}>
                <IconPlay size={13} /> Run matching engine
              </button>
            }
          />
        ) : candidates.data ? (
          <>
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th style={{ width: 170 }}>
                      {sortHeader("Score", "score")}
                    </th>
                    <th>
                      {sortHeader("Band", "band")}
                    </th>
                    <th>Customer A</th>
                    <th>Customer B</th>
                    <th>Safety flags</th>
                    <th>
                      {sortHeader("Decision", "decision")}
                    </th>
                    <th>
                      {sortHeader("Detected", "created")}
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {sortedCandidates.map((candidate: MatchCandidateItem) => (
                    <tr
                      key={candidate.id}
                      className="clickable"
                      onClick={() => setSelectedId(candidate.id)}
                      style={selectedId === candidate.id ? { background: "var(--primary-soft)" } : undefined}
                    >
                      <td>
                        <ScoreBar score={candidate.confidence_score} />
                      </td>
                      <td>
                        <BandBadge band={candidate.band} />
                      </td>
                      <td>
                        <div className="cell-main">{candidate.record_a.normalized_company_name ?? "—"}</div>
                        <div className="cell-sub mono">{candidate.record_a.batch_identifier}</div>
                      </td>
                      <td>
                        <div className="cell-main">{candidate.record_b.normalized_company_name ?? "—"}</div>
                        <div className="cell-sub mono">{candidate.record_b.batch_identifier}</div>
                      </td>
                      <td>
                        <div className="chip-row">
                          {candidate.safety_flags.length ? (
                            candidate.safety_flags.map((flag) => <FlagBadge key={flag} flag={flag} />)
                          ) : (
                            <span className="text-muted">—</span>
                          )}
                        </div>
                      </td>
                      <td>
                        <DecisionStatusBadge status={candidate.decision_status} />
                      </td>
                      <td style={{ whiteSpace: "nowrap" }}>{formatDateTime(candidate.created_at)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <TablePager total={candidates.data.total} limit={PAGE_SIZE} offset={offset} onPage={setOffset} />
          </>
        ) : null}
      </Card>

      {selectedId !== null ? (
        <Card style={{ marginTop: 18 }}>
          <CardHead
            title="Candidate explainability"
            hint="Every number behind the decision, straight from the engine"
            right={
              <div style={{ display: "flex", gap: 8 }}>
                <Link to="/reviews" className="btn btn-secondary btn-sm">
                  Open review queue
                </Link>
                <button className="btn btn-ghost btn-sm" onClick={() => setSelectedId(null)}>
                  <IconClose size={13} /> Close
                </button>
              </div>
            }
          />
          <div className="card-pad">
            <CandidateDetailPanel candidateId={selectedId} />
          </div>
        </Card>
      ) : null}
    </div>
  );
}

function StatChip({ label, value, color }: { label: string; value: number | string; color?: string }) {
  return (
    <div>
      <div className="kv-label">{label}</div>
      <div className="kv-value" style={color ? { color } : undefined}>
        {value}
      </div>
    </div>
  );
}
