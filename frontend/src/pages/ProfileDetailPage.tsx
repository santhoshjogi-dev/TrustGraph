/**
 * Module 5 — Customer 360: unified profile detail.
 * Golden-record fields, contributing source records, per-field provenance
 * (selected value, origin, reason, all values, conflicts) and profile
 * history — everything a reviewer needs to trust (or challenge) the merge.
 */

import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { getProfile } from "../api/services";
import { useApi } from "../hooks/useApi";
import type { ProvenanceItem } from "../types/api";
import {
  Badge,
  Card,
  CardHead,
  EmptyState,
  ErrorState,
  ProfileStatusBadge,
  SkeletonPage,
  Tabs,
  formatDateTime,
} from "../components/ui/primitives";
import { IconArrowRight, IconClock, IconGraph, IconLayers, IconShield, IconSplit } from "../components/layout/icons";

const FIELD_TITLES: Record<string, string> = {
  company_name: "Company name",
  address: "Address",
  phone: "Phone",
  tax_id: "Tax ID",
  email: "Email",
  domain: "Website",
};

type DetailTab = "overview" | "provenance" | "history";

export function ProfileDetailPage() {
  const { id } = useParams();
  const profileId = Number(id);
  // Guard inside the fetcher: a NaN id must not dispatch an API call at all
  // (the backend would answer 422); it surfaces as a local error instead.
  const profile = useApi(() => {
    if (Number.isNaN(profileId)) {
      return Promise.reject(new Error("Invalid profile id."));
    }
    return getProfile(profileId);
  }, [profileId]);
  const [tab, setTab] = useState<DetailTab>("overview");

  if (Number.isNaN(profileId)) return <ErrorState error={{ code: "BAD_REQUEST", message: "Invalid profile id." }} />;
  if (profile.loading && !profile.data) return <SkeletonPage />;
  if (profile.error) return <ErrorState error={profile.error} onRetry={profile.reload} />;
  if (!profile.data) return null;

  const data = profile.data;
  const anchor = data.members.find((member) => member.record_id === data.anchor_record_id);
  const conflicts = data.provenance.filter((row) => row.is_conflicted).length;
  const conflictedFields = data.provenance.filter((row) => row.is_conflicted);

  return (
    <div>
      <div className="page-header">
        <div>
          <div style={{ marginBottom: 8 }}>
            <Link to="/profiles" style={{ fontSize: 13, display: "inline-flex", alignItems: "center", gap: 5 }}>
              <span style={{ display: "inline-flex", transform: "rotate(180deg)" }}>
                <IconArrowRight size={13} />
              </span>
              Customer 360
            </Link>
          </div>
          <div style={{ display: "flex", gap: 14, alignItems: "center", flexWrap: "wrap" }}>
            <span className="profile-avatar" style={{ width: 46, height: 46, fontSize: 18 }}>
              {initials(data.canonical_name)}
            </span>
            <div>
              <h1 className="page-title" style={{ display: "flex", gap: 12, alignItems: "center", flexWrap: "wrap" }}>
                {data.canonical_name}
                <ProfileStatusBadge status={data.status} />
              </h1>
              <div className="page-subtitle" style={{ marginTop: 4 }}>
                Unified customer #{data.id} · {data.members.length} contributing record(s) · anchor{" "}
                <span className="mono">{anchor?.source_record_identifier ?? "—"}</span> · created{" "}
                {formatDateTime(data.created_at)}
              </div>
            </div>
          </div>
        </div>
        <div className="page-actions">
          <Link to={`/graph?customer=${data.id}`} className="btn btn-secondary">
            <IconGraph size={14} /> View in Knowledge Graph
          </Link>
        </div>
      </div>

      {/* Identity summary — always visible */}
      <Card className="card-pad section-gap">
        <div style={{ display: "flex", alignItems: "center", gap: 8, marginBottom: 14 }}>
          <span className="kpi-icon" style={{ width: 28, height: 28, borderRadius: 8, background: "var(--teal-soft)", color: "var(--teal-strong)" }}>
            <IconShield size={14} />
          </span>
          <div>
            <div className="card-title">Consolidated customer fields</div>
            <div className="card-hint">Golden-record values selected by the merge service with full provenance below</div>
          </div>
          {conflicts > 0 ? (
            <span style={{ marginLeft: "auto" }}>
              <Badge kind="danger">{conflicts} conflicted field{conflicts === 1 ? "" : "s"}</Badge>
            </span>
          ) : (
            <span style={{ marginLeft: "auto" }}>
              <Badge kind="success">No conflicts</Badge>
            </span>
          )}
        </div>
        <div className="kv-grid">
          <FieldBlock label="Company name" value={data.company_name} />
          <FieldBlock label="Address" value={data.address} />
          <FieldBlock label="Phone" value={data.phone} />
          <FieldBlock label="Tax ID" value={data.tax_id} mono />
          <FieldBlock label="Email" value={data.email} />
          <FieldBlock label="Website" value={data.domain} mono />
        </div>
      </Card>

      <div style={{ marginBottom: 14 }}>
        <Tabs<DetailTab>
          value={tab}
          onChange={setTab}
          options={[
            { value: "overview", label: "Source records" },
            { value: "provenance", label: "Field provenance", count: conflicts > 0 ? conflicts : undefined, countWarn: conflicts > 0 },
            { value: "history", label: "History" },
          ]}
        />
      </div>

      {tab === "overview" ? (
        <Card>
          <CardHead title="Contributing source records" hint="The original rows that feed this profile" />
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Record</th>
                  <th>Import batch</th>
                  <th>Company (normalized)</th>
                  <th>Link type</th>
                  <th>Added by</th>
                  <th>Joined</th>
                </tr>
              </thead>
              <tbody>
                {data.members.map((member) => (
                  <tr key={member.record_id}>
                    <td>
                      <div className="mono">{member.source_record_identifier}</div>
                      <div className="cell-sub">
                        {Object.entries(member.original_data)
                          .filter(([key]) => key.toLowerCase().includes("company"))
                          .map(([, value]) => String(value))
                          .join(" ") || "—"}
                      </div>
                    </td>
                    <td className="mono">{member.batch_identifier ?? "—"}</td>
                    <td>{member.company_name ?? "—"}</td>
                    <td>
                      <Badge kind={member.link_type === "anchor" ? "purple" : "accent"}>
                        {member.link_type === "anchor" ? (
                          <>
                            <IconLayers size={11} /> anchor
                          </>
                        ) : (
                          (member.link_type ?? "—")
                        )}
                      </Badge>
                    </td>
                    <td>{member.added_by ?? "system"}</td>
                    <td style={{ whiteSpace: "nowrap" }}>{formatDateTime(member.joined_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      ) : null}

      {tab === "provenance" ? (
        <Card className="card-pad">
          <div className="card-title" style={{ marginBottom: 4 }}>
            Field-level provenance
          </div>
          <div className="card-hint" style={{ marginBottom: 14 }}>
            For every profile field: which value was selected, from which record, why — and every
            other value seen across the contributing records.
          </div>
          <div className="grid-2" style={{ alignItems: "start" }}>
            {data.provenance.map((row) => (
              <ProvenanceCard key={row.field_name} row={row} />
            ))}
          </div>
          {conflictedFields.length > 0 ? (
            <div className="state-warning" style={{ marginTop: 14, marginBottom: 0 }}>
              <strong>Conflicts need attention:</strong> {conflictedFields.map((row) => FIELD_TITLES[row.field_name] ?? row.field_name).join(", ")} —
              values differ across contributing records. Review the details above.
            </div>
          ) : null}
        </Card>
      ) : null}

      {tab === "history" ? (
        <Card className="card-pad">
          <div className="card-title" style={{ marginBottom: 14 }}>
            Profile history
          </div>
          {data.history.length === 0 ? (
            <EmptyState icon={<IconClock size={22} />} title="No audit events recorded for this profile" />
          ) : (
            <ul className="timeline">
              {data.history.map((event) => (
                <li key={event.id}>
                  <div style={{ fontWeight: 600, color: "var(--text)", fontSize: 13 }}>
                    {event.action.replace(/_/g, " ")}
                  </div>
                  <div className="activity-meta">
                    {formatDateTime(event.created_at)} · actor {event.actor}
                  </div>
                  {Object.keys(event.details).length ? (
                    <pre className="explanation" style={{ marginTop: 6, maxHeight: 160, overflow: "auto" }}>
                      {JSON.stringify(event.details, null, 2)}
                    </pre>
                  ) : null}
                </li>
              ))}
            </ul>
          )}
        </Card>
      ) : null}
    </div>
  );
}

function initials(name: string): string {
  const parts = name.trim().split(/\s+/).slice(0, 2);
  return parts.map((part) => part[0]?.toUpperCase() ?? "").join("") || "C";
}

function FieldBlock({ label, value, mono }: { label: string; value: string | null; mono?: boolean }) {
  return (
    <div>
      <div className="kv-label">{label}</div>
      <div className={`kv-value${mono ? " mono" : ""}`}>{value ?? "—"}</div>
    </div>
  );
}

function ProvenanceCard({ row }: { row: ProvenanceItem }) {
  return (
    <div className="provenance-card" style={row.is_conflicted ? { borderColor: "color-mix(in srgb, var(--danger) 40%, transparent)" } : undefined}>
      <div style={{ display: "flex", justifyContent: "space-between", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
        <div className="card-title">{FIELD_TITLES[row.field_name] ?? row.field_name}</div>
        {row.is_conflicted ? (
          <Badge kind="danger">
            <IconSplit size={11} /> conflict
          </Badge>
        ) : (
          <Badge kind="success">consistent</Badge>
        )}
      </div>
      <div style={{ marginTop: 8 }}>
        <div className="kv-label">Selected value</div>
        <div className="kv-value" style={{ fontSize: 14 }}>
          {row.selected_value ?? "— (no value available)"}
        </div>
        <div style={{ fontSize: 12, color: "var(--text-muted)", marginTop: 2 }}>
          {row.selected_identifier ? (
            <>
              from record <span className="mono">{row.selected_identifier}</span> ({row.selected_record_id})
            </>
          ) : null}
          {row.selection_reason ? ` · reason: ${row.selection_reason}` : ""}
        </div>
      </div>
      {row.is_conflicted && row.conflict_note ? (
        <div className="state-error" style={{ marginTop: 10, marginBottom: 0 }}>
          {row.conflict_note}
        </div>
      ) : null}
      {row.all_values.length > 1 ? (
        <ul className="all-values">
          {row.all_values.map((entry) => (
            <li key={`${entry.record_id}-${entry.normalized ?? ""}`}>
              <span className="mono" style={{ color: "var(--text-muted)" }}>
                #{entry.record_id}
              </span>
              <span style={{ fontWeight: entry.record_id === row.selected_record_id ? 700 : 400 }}>
                {entry.value ?? entry.normalized ?? "—"}
              </span>
              {entry.record_id === row.selected_record_id ? <Badge kind="accent">selected</Badge> : null}
              {entry.normalized !== entry.value && entry.normalized ? (
                <span className="mono" style={{ color: "var(--text-muted)" }}>
                  → {entry.normalized}
                </span>
              ) : null}
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}
