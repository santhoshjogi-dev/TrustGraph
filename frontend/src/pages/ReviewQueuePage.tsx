/**
 * Module 4 — Human Review Queue.
 * Pending/decided tabs, full side-by-side comparison and REAL decision
 * actions (Accept / Reject / Keep Separate) persisted via
 * POST /api/reviews/candidates/{id}/decision. Duplicate decisions are
 * blocked server-side (409) and surfaced honestly.
 */

import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { getReviewQueue, recordDecision } from "../api/services";
import { ApiError } from "../api/client";
import { useApi } from "../hooks/useApi";
import { toast } from "../hooks/toast";
import type { DecisionValue, ReviewQueueItem } from "../types/api";
import {
  Badge,
  BandBadge,
  Card,
  CardHead,
  ConfirmDialog,
  DecisionStatusBadge,
  EmptyState,
  ErrorState,
  FlagBadge,
  LoadingBlock,
  ScoreBar,
  TablePager,
  formatDateTime,
  formatScore,
} from "../components/ui/primitives";
import { CandidateDetailPanel } from "../components/matching/CandidateDetailPanel";
import { IconArrowRight, IconMerge, IconReview, IconSplit, IconX } from "../components/layout/icons";

const PAGE_SIZE = 10;

const REVIEWER_STORAGE_KEY = "trustgraph.reviewer";
const REVIEWER_EVENT = "trustgraph:reviewer";

const DECISION_META: Record<
  DecisionValue,
  { label: string; buttonKind: string; title: string; body: string; confirmLabel: string; icon: typeof IconMerge }
> = {
  merged: {
    label: "Accept match",
    buttonKind: "success",
    title: "Accept this match and merge?",
    body:
      "The two records will be merged into one unified customer profile (or an existing profile will be extended). " +
      "The decision is final: it is stored once per candidate and preserved when matching is re-run.",
    confirmLabel: "Accept & merge",
    icon: IconMerge,
  },
  not_same: {
    label: "Reject match",
    buttonKind: "danger",
    title: "Reject this match?",
    body:
      "The pair will be recorded as 'not the same customer'. The decision is final and the records will never be " +
      "merged for this candidate.",
    confirmLabel: "Reject match",
    icon: IconX,
  },
  needs_more_info: {
    label: "Keep separate",
    buttonKind: "warning",
    title: "Keep these records separate?",
    body:
      "The pair will be parked as 'needs more information'. Nothing is merged; the candidate stays available for " +
      "future reference with its decision recorded.",
    confirmLabel: "Keep separate",
    icon: IconSplit,
  },
};

type QueueTab = "pending" | "auto_merged" | "rejected" | "review";

export function ReviewQueuePage() {
  const [tab, setTab] = useState<QueueTab>("pending");
  const [offset, setOffset] = useState(0);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [decide, setDecide] = useState<{ item: ReviewQueueItem; value: DecisionValue } | null>(null);
  const [notes, setNotes] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const [lastProfileLink, setLastProfileLink] = useState<string | null>(null);
  const [reviewerName, setReviewerName] = useState(window.localStorage.getItem(REVIEWER_STORAGE_KEY) ?? "");

  useEffect(() => {
    const sync = () => setReviewerName(window.localStorage.getItem(REVIEWER_STORAGE_KEY) ?? "");
    window.addEventListener(REVIEWER_EVENT, sync);
    window.addEventListener("storage", sync);
    return () => {
      window.removeEventListener(REVIEWER_EVENT, sync);
      window.removeEventListener("storage", sync);
    };
  }, []);

  const queue = useApi(
    () =>
      getReviewQueue({
        limit: PAGE_SIZE,
        offset,
        decision_status: tab,
        // Pending tab shows everything still awaiting a decision; decided tabs
        // focus on the review band where human judgement actually happened.
        band: tab === "pending" ? undefined : "review",
      }),
    [offset, tab],
  );

  const pendingCount = queue.data?.counts?.["pending"] ?? 0;

  async function confirmDecision() {
    if (!decide) return;
    let reviewer = reviewerName.trim();
    if (!reviewer) {
      reviewer = window.prompt("Reviewer name (recorded with the decision):") ?? "";
    }
    if (!reviewer.trim()) {
      toast.error("A reviewer name is required. Set it from the top-right profile menu.");
      return;
    }
    window.localStorage.setItem(REVIEWER_STORAGE_KEY, reviewer.trim());
    window.dispatchEvent(new CustomEvent(REVIEWER_EVENT));
    setBusy(true);
    setError(null);
    try {
      const result = await recordDecision(decide.item.id, decide.value, reviewer.trim(), notes || undefined);
      const profilePart = result.profile
        ? ` Profile action: ${result.profile.action} (customer #${result.profile.unified_customer_id} "${result.profile.canonical_name}").`
        : "";
      toast.success(`Decision "${decide.value}" recorded.${profilePart}`);
      if (result.profile?.unified_customer_id) {
        setLastProfileLink(`/profiles/${result.profile.unified_customer_id}`);
      }
      setDecide(null);
      setNotes("");
      queue.reload();
    } catch (err) {
      const apiError = err instanceof ApiError ? err : new ApiError(0, "UNKNOWN_ERROR", String(err), {});
      if (apiError.code === "DECISION_ALREADY_RECORDED") {
        toast.error("This pair was already decided (decisions are final). Refreshing the queue.");
        queue.reload();
      } else {
        setError(apiError);
        toast.error(`${apiError.code}: ${apiError.message}`);
      }
    } finally {
      setBusy(false);
    }
  }

  return (
    <div>
      <div className="page-header">
        <div>
          <h1 className="page-title">Human Review Queue</h1>
          <div className="page-subtitle">
            One decision per candidate pair — accepted matches merge into unified customer profiles.
            Decisions are final, audited and preserved across matching re-runs.
          </div>
        </div>
        <div className="page-actions">
          {lastProfileLink ? (
            <Link to={lastProfileLink} className="btn btn-secondary">
              Open last merged profile <IconArrowRight size={13} />
            </Link>
          ) : null}
        </div>
      </div>

      <div className="filter-bar">
        <div className="tabs" role="tablist">
          {(
            [
              ["pending", "Pending", pendingCount],
              ["auto_merged", "Accepted", undefined],
              ["rejected", "Rejected", undefined],
              ["review", "Kept separate", undefined],
            ] as const
          ).map(([value, label, count]) => (
            <button
              key={value}
              role="tab"
              aria-selected={tab === value}
              className={`tab${tab === value ? " on" : ""}`}
              onClick={() => {
                setTab(value);
                setOffset(0);
                setSelectedId(null);
              }}
            >
              {label}
              {value === "pending" && count !== undefined ? (
                <span className={`tab-count${count > 0 ? " warn" : ""}`}>{count}</span>
              ) : null}
            </button>
          ))}
        </div>
        {reviewerName ? (
          <span className="badge badge-accent" style={{ marginLeft: "auto" }}>
            Reviewer: {reviewerName}
          </span>
        ) : (
          <span className="badge badge-warning" style={{ marginLeft: "auto" }}>
            Reviewer name not set — you will be asked on first decision
          </span>
        )}
      </div>

      <Card style={{ marginBottom: 18 }}>
        {queue.loading ? (
          <LoadingBlock />
        ) : queue.error ? (
          <div className="card-pad">
            <ErrorState error={queue.error} onRetry={queue.reload} />
          </div>
        ) : queue.data && queue.data.items.length === 0 ? (
          <EmptyState
            icon={<IconReview size={22} />}
            title={tab === "pending" ? "Nothing waiting for review" : "No decisions recorded in this category yet"}
            hint={tab === "pending" ? "Run the matching engine and review-band candidates will appear here." : undefined}
          />
        ) : queue.data ? (
          <>
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th style={{ width: 170 }}>Confidence</th>
                    <th>Band</th>
                    <th>Customer A</th>
                    <th>Customer B</th>
                    <th>Flags</th>
                    <th>Status</th>
                    <th>Detected</th>
                  </tr>
                </thead>
                <tbody>
                  {queue.data.items.map((item) => (
                    <tr
                      key={item.id}
                      className={`clickable${selectedId === item.id ? " selected" : ""}`}
                      onClick={() => setSelectedId(item.id === selectedId ? null : item.id)}
                    >
                      <td>
                        <ScoreBar score={item.confidence_score} />
                      </td>
                      <td>
                        <BandBadge band={item.band} />
                      </td>
                      <td>
                        <div className="cell-main">{item.record_a.normalized_company_name ?? "—"}</div>
                        <div className="cell-sub mono">{item.record_a.batch_identifier}</div>
                      </td>
                      <td>
                        <div className="cell-main">{item.record_b.normalized_company_name ?? "—"}</div>
                        <div className="cell-sub mono">{item.record_b.batch_identifier}</div>
                      </td>
                      <td>
                        <div className="chip-row">
                          {item.safety_flags.length ? (
                            item.safety_flags.map((flag) => <FlagBadge key={flag} flag={flag} />)
                          ) : (
                            <span className="text-muted">—</span>
                          )}
                        </div>
                      </td>
                      <td>
                        <DecisionStatusBadge status={item.decision_status} />
                        {item.review_decision ? (
                          <div className="cell-sub">
                            by {item.review_decision.reviewer}
                          </div>
                        ) : null}
                      </td>
                      <td style={{ whiteSpace: "nowrap" }}>{formatDateTime(item.created_at)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <TablePager total={queue.data.total} limit={PAGE_SIZE} offset={offset} onPage={setOffset} />
          </>
        ) : null}
      </Card>

      {selectedId !== null ? (
        <Card>
          <CardHead
            title="Review candidate"
            hint="Compare every field, then record one final decision"
            right={
              <button className="btn btn-ghost btn-sm" onClick={() => setSelectedId(null)}>
                <IconX size={13} /> Close
              </button>
            }
          />
          <div className="card-pad">
            <CandidateDetailPanel candidateId={selectedId} />

            {tab === "pending" ? (
              <div
                className="card card-pad"
                style={{
                  marginTop: 14,
                  borderColor: "var(--border-strong)",
                  background: "var(--surface-inset)",
                }}
              >
                <div className="card-title" style={{ marginBottom: 4 }}>
                  Record your decision
                </div>
                <div className="card-hint" style={{ marginBottom: 14, display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
                  Reviewer:
                  <Badge kind={reviewerName ? "accent" : "warning"}>{reviewerName || "not set — you will be asked"}</Badge>
                  <span>· decisions are final and audit-logged</span>
                </div>
                <div style={{ display: "flex", gap: 10, flexWrap: "wrap" }}>
                  {(Object.keys(DECISION_META) as DecisionValue[]).map((value) => {
                    const meta = DECISION_META[value];
                    return (
                      <button
                        key={value}
                        className={`btn btn-${meta.buttonKind}`}
                        onClick={() => {
                          const item = queue.data?.items.find((entry) => entry.id === selectedId);
                          if (item) setDecide({ item, value });
                        }}
                      >
                        <meta.icon size={14} />
                        {meta.label}
                      </button>
                    );
                  })}
                </div>
                {error ? (
                  <div className="state-error" style={{ marginTop: 12, marginBottom: 0 }}>
                    <strong>{error.code}</strong> — {error.message}
                  </div>
                ) : null}
              </div>
            ) : null}
          </div>
        </Card>
      ) : null}

      <ConfirmDialog
        open={decide !== null}
        title={decide ? DECISION_META[decide.value].title : ""}
        body={
          decide ? (
            <div>
              <div className="value-diff" style={{ marginBottom: 12 }}>
                <div className="value-diff-row">
                  <div className="fld">Record A</div>
                  <div className="val">{decide.item.record_a.normalized_company_name}</div>
                </div>
                <div className="value-diff-row">
                  <div className="fld">Record B</div>
                  <div className="val">{decide.item.record_b.normalized_company_name}</div>
                </div>
                <div className="value-diff-row">
                  <div className="fld">Confidence</div>
                  <div className="val num">
                    {formatScore(decide.item.confidence_score)} · {decide.item.band}
                  </div>
                </div>
              </div>
              <div>{DECISION_META[decide.value].body}</div>
              <div style={{ marginTop: 12 }}>
                <label className="label" htmlFor="review-notes">
                  Notes (optional, stored with the decision)
                </label>
                <textarea
                  id="review-notes"
                  className="textarea"
                  rows={3}
                  value={notes}
                  onChange={(event) => setNotes(event.target.value)}
                  placeholder="e.g. Same GSTIN and address confirmed manually"
                />
              </div>
            </div>
          ) : null
        }
        confirmLabel={decide ? DECISION_META[decide.value].confirmLabel : ""}
        confirmKind={decide ? (DECISION_META[decide.value].buttonKind as "success" | "danger" | "warning") : "primary"}
        busy={busy}
        onConfirm={confirmDecision}
        onCancel={() => {
          setDecide(null);
          setNotes("");
        }}
      />
    </div>
  );
}
