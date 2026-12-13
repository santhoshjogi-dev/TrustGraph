/**
 * Module 7 — Audit Logs.
 * Read-only view over GET /api/audit/events: the real append-only trail
 * written by imports, matching runs, the schema migration and review actions.
 * Presented as a scannable timeline with filters and expandable details.
 */

import { useState } from "react";
import type { CSSProperties } from "react";
import { listAuditEvents } from "../api/services";
import { useApi } from "../hooks/useApi";
import { useDebouncedValue } from "../hooks/useDebouncedValue";
import {
  AuditActionBadge,
  Badge,
  Card,
  CardHead,
  EmptyState,
  ErrorState,
  LoadingBlock,
  SearchInput,
  TablePager,
  formatDateTime,
} from "../components/ui/primitives";
import {
  IconActivity,
  IconDatabase,
  IconFile,
  IconGraph,
  IconLayers,
  IconMerge,
  IconReview,
  IconShield,
} from "../components/layout/icons";

const PAGE_SIZE = 15;

const ENTITY_TYPES = [
  ["", "All entity types"],
  ["import_batch", "Import batches"],
  ["match_run", "Matching runs"],
  ["match_candidate", "Match candidates / decisions"],
  ["unified_customer", "Unified customer profiles"],
  ["schema_migration", "Schema migration"],
];

const EVENT_ICONS: Record<string, { icon: typeof IconActivity; color: string }> = {
  import_completed: { icon: IconFile, color: "var(--primary)" },
  matching_executed: { icon: IconLayers, color: "var(--purple)" },
  review_decision_recorded: { icon: IconReview, color: "var(--warning)" },
  profile_created: { icon: IconMerge, color: "var(--success)" },
  record_merged: { icon: IconMerge, color: "var(--success)" },
  profiles_merged: { icon: IconMerge, color: "var(--success)" },
  profile_superseded: { icon: IconGraph, color: "var(--text-muted)" },
  already_merged: { icon: IconMerge, color: "var(--cyan)" },
  duplicate_decisions_archived: { icon: IconShield, color: "var(--text-muted)" },
  duplicate_review_decisions_detected: { icon: IconShield, color: "var(--warning)" },
};

const EVENT_LABELS: Record<string, string> = {
  import_completed: "Import completed",
  matching_executed: "Matching executed",
  review_decision_recorded: "Review decision recorded",
  profile_created: "Profile created",
  record_merged: "Record merged into profile",
  profiles_merged: "Profiles merged",
  profile_superseded: "Profile superseded",
  already_merged: "Merge skipped (already one profile)",
  duplicate_decisions_archived: "Duplicate decisions archived",
  duplicate_review_decisions_detected: "Duplicate review decisions detected",
};

export function AuditPage() {
  const [entityType, setEntityType] = useState("");
  const [action, setAction] = useState("");
  const [search, setSearch] = useState("");
  const [offset, setOffset] = useState(0);
  const [expanded, setExpanded] = useState<number | null>(null);
  // Debounce the free-text query so typing fires one request, not one per keystroke.
  const debouncedSearch = useDebouncedValue(search);

  const events = useApi(
    () =>
      listAuditEvents({
        limit: PAGE_SIZE,
        offset,
        entity_type: entityType || undefined,
        action: action || undefined,
        q: debouncedSearch || undefined,
      }),
    [offset, entityType, action, debouncedSearch],
  );

  return (
    <div>
      <div className="page-header">
        <div>
          <h1 className="page-title">Audit Logs</h1>
          <div className="page-subtitle">
            Append-only trail of every operation: imports, matching runs, review decisions and
            profile merges. Events are written by the backend itself — nothing here is generated
            for display.
          </div>
        </div>
        <div className="page-actions">
          <span className="badge badge-muted">
            <IconShield size={12} /> Append-only · backend written
          </span>
        </div>
      </div>

      <Card>
        <CardHead title="Event trail" hint="Newest first — click an event to inspect its stored details" />
        <div className="card-pad" style={{ paddingBottom: 0 }}>
          <div className="filter-bar">
            <select
              className="select"
              value={entityType}
              aria-label="Filter by entity type"
              onChange={(event) => {
                setEntityType(event.target.value);
                setOffset(0);
              }}
            >
              {ENTITY_TYPES.map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </select>
            <input
              className="input"
              placeholder="Action code (e.g. import_completed)"
              value={action}
              aria-label="Filter by action code"
              onChange={(event) => {
                setAction(event.target.value);
                setOffset(0);
              }}
              style={{ width: 240 }}
            />
            <SearchInput
              value={search}
              onChange={(value) => {
                setSearch(value);
                setOffset(0);
              }}
              placeholder="Search details and actors…"
              ariaLabel="Search audit details"
            />
          </div>
        </div>

        {events.loading ? (
          <LoadingBlock />
        ) : events.error ? (
          <div className="card-pad">
            <ErrorState error={events.error} onRetry={events.reload} />
          </div>
        ) : events.data && events.data.events.length === 0 ? (
          <EmptyState icon={<IconDatabase size={22} />} title="No audit events match the current filters" />
        ) : events.data ? (
          <>
            <div className="card-pad" style={{ paddingTop: 6 }}>
              <ul className="timeline">
                {events.data.events.map((event) => {
                  const config = EVENT_ICONS[event.action] ?? { icon: IconActivity, color: "var(--text-muted)" };
                  const hasDetails = Object.keys(event.details).length > 0;
                  const isExpanded = expanded === event.id;
                  return (
                    <li
                      key={event.id}
                      style={{ "--timeline-dot": config.color } as CSSProperties}
                      className="clickable"
                      onClick={() => setExpanded(isExpanded ? null : event.id)}
                    >
                      <span className="timeline-icon">
                        <config.icon size={12} />
                      </span>
                      <div className="activity-row">
                        <span className="activity-title">{EVENT_LABELS[event.action] ?? event.action}</span>
                        <AuditActionBadge action={event.action} />
                        <Badge kind="muted">
                          {event.entity_type} <span className="mono">#{event.entity_id}</span>
                        </Badge>
                      </div>
                      <div className="activity-meta">
                        {formatDateTime(event.created_at)} · actor <b>{event.actor}</b>
                        {hasDetails ? (
                          <span className="text-muted"> · {isExpanded ? "click to collapse" : "click to expand details"}</span>
                        ) : null}
                      </div>
                      {isExpanded && hasDetails ? (
                        <pre className="explanation" style={{ marginTop: 8, maxHeight: 240, overflow: "auto" }}>
                          {JSON.stringify(event.details, null, 2)}
                        </pre>
                      ) : null}
                    </li>
                  );
                })}
              </ul>
            </div>
            <TablePager total={events.data.total} limit={PAGE_SIZE} offset={offset} onPage={setOffset} />
          </>
        ) : null}
      </Card>
    </div>
  );
}
