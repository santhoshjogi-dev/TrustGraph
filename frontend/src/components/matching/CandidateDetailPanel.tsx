/**
 * Full explainability view for one match candidate: side-by-side records,
 * per-field evidence (similarity × weight = contribution), safety rules,
 * missing/conflicting fields and the engine's own explanation text.
 * Used by the Matching Workspace and the Review Queue.
 */

import { useEffect, useState } from "react";
import { getCandidateDetail } from "../../api/services";
import { ApiError } from "../../api/client";
import type { CandidateDetail } from "../../types/api";
import {
  ActionBadge,
  BandBadge,
  Badge,
  ConfidenceRing,
  DecisionStatusBadge,
  ErrorState,
  FlagBadge,
  LoadingBlock,
  ScoreBar,
  formatDateTime,
  formatScore,
  scoreColor,
} from "../ui/primitives";

const FIELD_TITLES: Record<string, string> = {
  company_name: "Company name",
  address: "Address",
  phone: "Phone",
  tax_id: "Tax ID",
  email: "Email",
  domain: "Website",
};

function displayValue(record: CandidateDetail["record_a"], field: string): string {
  const raw = record.original_data[field];
  if (typeof raw === "string" && raw.trim()) return raw.trim();
  const normalized = record.normalized[field as keyof typeof record.normalized];
  return normalized ?? "—";
}

function normalizedValue(record: CandidateDetail["record_a"], field: string): string {
  return record.normalized[field as keyof typeof record.normalized] ?? "—";
}

export function CandidateDetailPanel({ candidateId }: { candidateId: number }) {
  const [detail, setDetail] = useState<CandidateDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<ApiError | null>(null);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    getCandidateDetail(candidateId)
      .then((data) => {
        if (!cancelled) setDetail(data);
      })
      .catch((err: unknown) => {
        if (!cancelled) {
          setError(err instanceof ApiError ? err : new ApiError(0, "UNKNOWN_ERROR", String(err), {}));
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [candidateId]);

  if (loading) return <LoadingBlock label="Loading candidate detail…" />;
  if (error) return <ErrorState error={error} />;
  if (!detail) return null;

  const evidenceByField = new Map(detail.evidence.map((item) => [item.field_name, item]));
  const allFields = Array.from(
    new Set([...Object.keys(detail.record_a.normalized), ...Object.keys(detail.record_b.normalized)]),
  );
  const maxContribution = Math.max(...detail.evidence.map((item) => item.contribution), 0.0001);

  return (
    <div>
      {/* Summary bar */}
      <div className="filter-bar" style={{ alignItems: "center" }}>
        <ConfidenceRing score={detail.confidence_score} />
        <div className="confidence-ring-label">
          <div className="confidence-ring-value">{formatScore(detail.confidence_score)}</div>
          <div>confidence score</div>
        </div>
        <BandBadge band={detail.band} />
        <ActionBadge action={detail.recommended_action} />
        <DecisionStatusBadge status={detail.decision_status} />
        {detail.safety_flags.map((flag) => (
          <FlagBadge key={flag} flag={flag} />
        ))}
        <span className="text-muted" style={{ fontSize: 12, marginLeft: "auto" }}>
          Candidate #{detail.id} · pair {detail.pair_key} · run {detail.last_run_identifier ?? "—"}
        </span>
      </div>

      {detail.review_decision ? (
        <div className="state-info" style={{ display: "flex", gap: 10, alignItems: "flex-start" }}>
          <span className="toast-icon" style={{ display: "inline-flex", marginTop: 1, flexShrink: 0, color: "var(--primary)" }}>
            <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
              <path d="M12 3v18M5 7l7-4 7 4" />
              <path d="M3 13h4M17 13h4M4 21h16" />
            </svg>
          </span>
          <span>
            Human decision recorded: <strong>{detail.review_decision.decision}</strong> by{" "}
            <strong>{detail.review_decision.reviewer}</strong>
            {detail.review_decision.reason ? ` — "${detail.review_decision.reason}"` : ""} ·{" "}
            {formatDateTime(detail.review_decision.created_at)}
          </span>
        </div>
      ) : null}

      {/* Side-by-side comparison */}
      <div className="card" style={{ marginBottom: 14, overflow: "hidden" }}>
        <div className="card-pad" style={{ paddingBottom: 8 }}>
          <div className="card-title">Side-by-side comparison</div>
          <div className="card-hint">
            Original (as uploaded) above the normalized value used by the engine.{" "}
            {detail.record_a.batch_identifier} vs {detail.record_b.batch_identifier}
          </div>
        </div>
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th style={{ width: 120 }}>Field</th>
                <th>
                  <span className="record-panel-tag a" style={{ marginRight: 8 }}>
                    A
                  </span>
                  {detail.record_a.source_record_identifier}
                </th>
                <th>
                  <span className="record-panel-tag b" style={{ marginRight: 8 }}>
                    B
                  </span>
                  {detail.record_b.source_record_identifier}
                </th>
                <th style={{ width: 160 }}>Similarity</th>
              </tr>
            </thead>
            <tbody>
              {allFields.map((field) => {
                const evidence = evidenceByField.get(field);
                const conflicting = detail.conflicting_fields.includes(field);
                const missing = detail.missing_fields.includes(field);
                return (
                  <tr key={field}>
                    <td style={{ fontWeight: 600 }}>{FIELD_TITLES[field] ?? field}</td>
                    <td>
                      <div>{displayValue(detail.record_a, field)}</div>
                      <div className="cell-sub mono">{normalizedValue(detail.record_a, field)}</div>
                    </td>
                    <td>
                      <div>{displayValue(detail.record_b, field)}</div>
                      <div className="cell-sub mono">{normalizedValue(detail.record_b, field)}</div>
                    </td>
                    <td>
                      {missing ? (
                        <Badge kind="warning">missing — excluded</Badge>
                      ) : conflicting ? (
                        <Badge kind="danger">conflict — scored 0</Badge>
                      ) : evidence ? (
                        <div style={{ display: "flex", flexDirection: "column", gap: 3 }}>
                          <span style={{ color: scoreColor(evidence.similarity_score), fontWeight: 650 }}>
                            {formatScore(evidence.similarity_score)}
                            {evidence.method ? ` (${evidence.method})` : ""}
                          </span>
                          <div className="score-bar" style={{ minWidth: 90, maxWidth: 130 }}>
                            <div
                              className="score-bar-fill"
                              style={{ width: `${Math.round(evidence.similarity_score * 100)}%`, background: scoreColor(evidence.similarity_score) }}
                            />
                          </div>
                        </div>
                      ) : (
                        "—"
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>

      <div className="grid-2" style={{ alignItems: "start" }}>
        {/* Scored evidence */}
        <div className="card card-pad">
          <div className="card-title" style={{ marginBottom: 10 }}>
            Scored evidence
          </div>
          {detail.evidence.length === 0 ? (
            <div className="state-block" style={{ padding: 20 }}>
              No comparable fields — nothing was scored.
            </div>
          ) : (
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Field</th>
                    <th style={{ width: 110 }}>Similarity</th>
                    <th style={{ width: 70 }}>× Weight</th>
                    <th style={{ width: 130 }}>= Contribution</th>
                  </tr>
                </thead>
                <tbody>
                  {detail.evidence.map((item) => (
                    <tr key={item.field_name}>
                      <td>{FIELD_TITLES[item.field_name] ?? item.field_name}</td>
                      <td className="mono">{formatScore(item.similarity_score)}</td>
                      <td className="mono">{item.weight.toFixed(2)}</td>
                      <td>
                        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                          <span className="mono" style={{ fontWeight: 700 }}>
                            {formatScore(item.contribution)}
                          </span>
                          <div className="score-bar" style={{ minWidth: 50 }}>
                            <div
                              className="score-bar-fill"
                              style={{
                                width: `${Math.round((item.contribution / maxContribution) * 100)}%`,
                                background: "var(--purple)",
                                opacity: 0.75,
                              }}
                            />
                          </div>
                        </div>
                      </td>
                    </tr>
                  ))}
                  <tr>
                    <td style={{ fontWeight: 650 }}>Final score</td>
                    <td colSpan={2} className="text-muted" style={{ fontSize: 12 }}>
                      renormalized over comparable weight
                    </td>
                    <td className="mono" style={{ fontWeight: 700, fontSize: 13.5 }}>
                      {formatScore(detail.confidence_score)}
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
          )}
          {detail.missing_fields.length ? (
            <div style={{ marginTop: 10 }}>
              <Badge kind="warning">Missing on one side: {detail.missing_fields.join(", ")}</Badge>
            </div>
          ) : null}
        </div>

        {/* Safety rules + explanation */}
        <div className="card card-pad">
          <div className="card-title" style={{ marginBottom: 10 }}>
            Safety rules &amp; engine explanation
          </div>
          <div className="chip-row" style={{ marginBottom: 12 }}>
            {detail.rule_results.map((result) => (
              <Badge key={result.rule} kind={result.triggered ? "danger" : "success"}>
                {result.rule}: {result.triggered ? "TRIGGERED" : "passed"}
              </Badge>
            ))}
          </div>
          <pre className="explanation">{detail.explanation ?? "No explanation stored."}</pre>
          <div style={{ marginTop: 12 }}>
            <ScoreBar score={detail.confidence_score} />
          </div>
        </div>
      </div>
    </div>
  );
}
