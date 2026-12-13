/**
 * Shared UI primitives — badges, cards, metric tiles, states, tables,
 * dialogs, tabs, stepper, confidence ring and formatting helpers.
 * Everything styles itself exclusively through the semantic design tokens
 * in styles/tokens.css, so light/dark themes come for free.
 */

import { CSSProperties, ReactNode, useEffect } from "react";
import { Link } from "react-router-dom";
import { IconAlertTriangle, IconCheckCircle, IconInfo, IconX, IconXCircle } from "../layout/icons";

/* ------------------------------- badges ------------------------------ */
const BADGE_KINDS: Record<string, string> = {
  muted: "badge-muted",
  success: "badge-success",
  warning: "badge-warning",
  danger: "badge-danger",
  info: "badge-info",
  accent: "badge-accent",
  purple: "badge-purple",
  teal: "badge-teal",
};

export function Badge({ kind = "muted", children }: { kind?: keyof typeof BADGE_KINDS | string; children: ReactNode }) {
  return <span className={`badge ${BADGE_KINDS[kind] ?? "badge-muted"}`}>{children}</span>;
}

const BAND_BADGES: Record<string, { kind: string; label: string }> = {
  auto_match: { kind: "success", label: "Auto match" },
  review: { kind: "warning", label: "Review" },
  keep_separate: { kind: "muted", label: "Keep separate" },
};

export function BandBadge({ band }: { band: string | null }) {
  if (!band) return <Badge kind="muted">unknown</Badge>;
  const config = BAND_BADGES[band] ?? { kind: "muted", label: band };
  return <Badge kind={config.kind}>{config.label}</Badge>;
}

const ACTION_LABELS: Record<string, string> = {
  auto_merge: "Auto merge",
  human_review: "Human review",
  keep_separate: "Keep separate",
};

export function ActionBadge({ action }: { action: string | null }) {
  if (!action) return <Badge kind="muted">—</Badge>;
  return <Badge kind="info">{ACTION_LABELS[action] ?? action}</Badge>;
}

const STATUS_BADGES: Record<string, { kind: string; label: string }> = {
  pending: { kind: "accent", label: "Pending" },
  auto_merged: { kind: "success", label: "Merged" },
  rejected: { kind: "danger", label: "Rejected" },
  review: { kind: "warning", label: "Kept separate" },
};

export function DecisionStatusBadge({ status }: { status: string }) {
  const config = STATUS_BADGES[status] ?? { kind: "muted", label: status };
  return <Badge kind={config.kind}>{config.label}</Badge>;
}

const DECISION_LABELS: Record<string, { kind: string; label: string }> = {
  merged: { kind: "success", label: "Accepted (merged)" },
  not_same: { kind: "danger", label: "Rejected (not same)" },
  needs_more_info: { kind: "warning", label: "Keep separate (needs info)" },
};

export function DecisionBadge({ decision }: { decision: string }) {
  const config = DECISION_LABELS[decision] ?? { kind: "muted", label: decision };
  return <Badge kind={config.kind}>{config.label}</Badge>;
}

const PROFILE_STATUS: Record<string, { kind: string; label: string }> = {
  active: { kind: "success", label: "Active" },
  superseded: { kind: "muted", label: "Superseded" },
};

export function ProfileStatusBadge({ status }: { status: string }) {
  const config = PROFILE_STATUS[status] ?? { kind: "muted", label: status };
  return <Badge kind={config.kind}>{config.label}</Badge>;
}

export const AUDIT_ACTIONS: Record<string, { kind: string; label: string }> = {
  import_completed: { kind: "accent", label: "Import completed" },
  matching_executed: { kind: "purple", label: "Matching executed" },
  review_decision_recorded: { kind: "warning", label: "Review decision" },
  profile_created: { kind: "success", label: "Profile created" },
  record_merged: { kind: "success", label: "Record merged" },
  profiles_merged: { kind: "success", label: "Profiles merged" },
  profile_superseded: { kind: "muted", label: "Profile superseded" },
  already_merged: { kind: "info", label: "Already merged" },
  duplicate_decisions_archived: { kind: "muted", label: "Decisions archived" },
  duplicate_review_decisions_detected: { kind: "warning", label: "Duplicates detected" },
};

export function AuditActionBadge({ action }: { action: string }) {
  const config = AUDIT_ACTIONS[action] ?? { kind: "muted", label: action };
  return <Badge kind={config.kind}>{config.label}</Badge>;
}

export function FlagBadge({ flag }: { flag: string }) {
  const labels: Record<string, string> = {
    CONFLICTING_TAX_ID: "Conflicting tax ID",
    SINGLE_FIELD_EVIDENCE: "Single-field evidence",
  };
  return <Badge kind="danger">{labels[flag] ?? flag}</Badge>;
}

/* ----------------------------- formatting ---------------------------- */
export function formatDateTime(value: string | null | undefined): string {
  if (!value) return "—";
  const date = new Date(value.endsWith("Z") || value.includes("+") ? value : `${value}Z`);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString(undefined, {
    year: "numeric",
    month: "short",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function formatRelative(value: string | null | undefined): string {
  if (!value) return "—";
  const date = new Date(value.endsWith("Z") || value.includes("+") ? value : `${value}Z`);
  if (Number.isNaN(date.getTime())) return value;
  const diff = Date.now() - date.getTime();
  const minutes = Math.round(diff / 60000);
  if (minutes < 1) return "just now";
  if (minutes < 60) return `${minutes}m ago`;
  const hours = Math.round(minutes / 60);
  if (hours < 24) return `${hours}h ago`;
  const days = Math.round(hours / 24);
  if (days < 30) return `${days}d ago`;
  return formatDateTime(value);
}

export function formatScore(score: number): string {
  return score.toFixed(4);
}

export function scoreColor(score: number): string {
  if (score >= 0.9) return "var(--success)";
  if (score >= 0.65) return "var(--warning)";
  return "var(--chart-5)";
}

export function ScoreBar({ score }: { score: number }) {
  return (
    <div className="score-cell">
      <div className="score-bar">
        <div className="score-bar-fill" style={{ width: `${Math.round(score * 100)}%`, background: scoreColor(score) }} />
      </div>
      <span className="score-num">{formatScore(score)}</span>
    </div>
  );
}

export function ConfidenceRing({ score, size = 46 }: { score: number; size?: number }) {
  const stroke = 5;
  const radius = (size - stroke) / 2;
  const circumference = 2 * Math.PI * radius;
  const color = scoreColor(score);
  return (
    <div className="confidence-ring">
      <svg width={size} height={size} role="img" aria-label={`Confidence ${formatScore(score)}`}>
        <circle cx={size / 2} cy={size / 2} r={radius} fill="none" stroke="var(--surface-3)" strokeWidth={stroke} />
        <circle
          cx={size / 2}
          cy={size / 2}
          r={radius}
          fill="none"
          stroke={color}
          strokeWidth={stroke}
          strokeLinecap="round"
          strokeDasharray={circumference}
          strokeDashoffset={circumference * (1 - Math.min(Math.max(score, 0), 1))}
          transform={`rotate(-90 ${size / 2} ${size / 2})`}
        />
        <text
          x="50%"
          y="52%"
          textAnchor="middle"
          dominantBaseline="middle"
          fill="var(--text)"
          fontSize={size * 0.26}
          fontWeight={700}
          fontFamily="var(--font)"
        >
          {Math.round(score * 100)}
        </text>
      </svg>
    </div>
  );
}

/* ------------------------------- cards ------------------------------- */
export function Card({
  children,
  className = "",
  style,
}: {
  children: ReactNode;
  className?: string;
  style?: CSSProperties;
}) {
  return (
    <div className={`card ${className}`} style={style}>
      {children}
    </div>
  );
}

export function CardHead({
  title,
  hint,
  right,
}: {
  title: string;
  hint?: string;
  right?: ReactNode;
}) {
  return (
    <div className="card-head">
      <div>
        <div className="card-title">{title}</div>
        {hint ? <div className="card-hint">{hint}</div> : null}
      </div>
      {right ? <div className="card-head-actions">{right}</div> : null}
    </div>
  );
}

/* ------------------------------- states ------------------------------ */
export function LoadingBlock({ label = "Loading…" }: { label?: string }) {
  return (
    <div className="loading-block">
      <div className="spinner" />
      <div className="loading-label">{label}</div>
    </div>
  );
}

export function Skeleton({ height = 14, width, style }: { height?: number; width?: number | string; style?: CSSProperties }) {
  return <div className="skeleton" style={{ height, width, ...style }} />;
}

export function SkeletonPage() {
  return (
    <div>
      <div style={{ marginBottom: 22 }}>
        <Skeleton height={24} width={260} />
        <div style={{ marginTop: 10 }}>
          <Skeleton height={13} width={420} />
        </div>
      </div>
      <div className="kpi-grid">
        {[0, 1, 2, 3].map((index) => (
          <div key={index} className="card card-pad">
            <Skeleton height={34} width={34} style={{ borderRadius: 9 }} />
            <div style={{ marginTop: 12 }}>
              <Skeleton height={26} width={90} />
            </div>
            <div style={{ marginTop: 10 }}>
              <Skeleton height={11} width={150} />
            </div>
          </div>
        ))}
      </div>
      <div className="grid-2">
        {[0, 1].map((index) => (
          <div key={index} className="card">
            <div className="card-pad">
              <Skeleton height={14} width={180} />
              <div style={{ marginTop: 16 }}>
                <Skeleton height={190} style={{ borderRadius: 10 }} />
              </div>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}

export function EmptyState({
  title,
  hint,
  icon,
  action,
}: {
  title: string;
  hint?: string;
  icon?: ReactNode;
  action?: ReactNode;
}) {
  return (
    <div className="state-block">
      <div className="state-icon">{icon ?? <IconInboxGlyph />}</div>
      <h3>{title}</h3>
      {hint ? <div className="state-hint">{hint}</div> : null}
      {action ? <div className="state-actions">{action}</div> : null}
    </div>
  );
}

function IconInboxGlyph() {
  return (
    <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
      <path d="M22 12h-6l-2 3h-4l-2-3H2" />
      <path d="M5.5 5h13L22 12v6a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2v-6Z" />
    </svg>
  );
}

export function ErrorState({ error, onRetry }: { error: { code: string; message: string }; onRetry?: () => void }) {
  return (
    <div className="state-error" role="alert">
      <strong>{error.code === "NETWORK_ERROR" ? "API unreachable" : `Error ${error.code}`}</strong>
      <div style={{ marginTop: 4 }}>{error.message}</div>
      {onRetry ? (
        <div style={{ marginTop: 10 }}>
          <button className="btn btn-secondary btn-sm" onClick={onRetry}>
            Retry
          </button>
        </div>
      ) : null}
    </div>
  );
}

/* ---------------------------- metric cards --------------------------- */
/**
 * KPI tile in the reference layout: colorful rounded-square icon on the left,
 * white label beside it, large bold value underneath. `accent` is the icon
 * background (solid color or gradient); all colors come from the dashboard.
 */
export function MetricCard({
  label,
  value,
  icon,
  accent = "var(--primary)",
  to,
}: {
  label: string;
  value: ReactNode;
  icon?: ReactNode;
  accent?: string;
  to?: string;
}) {
  const vars = { "--kpi-accent": accent } as CSSProperties;
  const body = (
    <>
      <div className="kpi-top">
        <span className="kpi-icon">{icon}</span>
        <span className="kpi-label">{label}</span>
      </div>
      <div className="kpi-value">{value}</div>
    </>
  );
  if (to) {
    return (
      <Link to={to} className="card kpi-card" style={vars}>
        {body}
      </Link>
    );
  }
  return (
    <div className="card kpi-card" style={vars}>
      {body}
    </div>
  );
}

/* ------------------------------ inputs ------------------------------- */
export function SearchInput({
  value,
  onChange,
  placeholder,
  ariaLabel,
}: {
  value: string;
  onChange: (value: string) => void;
  placeholder?: string;
  ariaLabel?: string;
}) {
  return (
    <div className="search-input">
      <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" aria-hidden>
        <circle cx="11" cy="11" r="7" />
        <path d="m20.5 20.5-4.6-4.6" />
      </svg>
      <input
        className="input"
        type="search"
        value={value}
        aria-label={ariaLabel ?? "Search"}
        placeholder={placeholder}
        onChange={(event) => onChange(event.target.value)}
      />
    </div>
  );
}

/* -------------------------- tabs (segmented) ------------------------- */
export function Tabs<T extends string>({
  value,
  options,
  onChange,
}: {
  value: T;
  options: { value: T; label: ReactNode; count?: number; countWarn?: boolean }[];
  onChange: (value: T) => void;
}) {
  return (
    <div className="tabs" role="tablist">
      {options.map((option) => (
        <button
          key={option.value}
          role="tab"
          aria-selected={value === option.value}
          className={`tab${value === option.value ? " on" : ""}`}
          onClick={() => onChange(option.value)}
        >
          {option.label}
          {option.count !== undefined ? (
            <span className={`tab-count${option.countWarn ? " warn" : ""}`}>{option.count}</span>
          ) : null}
        </button>
      ))}
    </div>
  );
}

/* ------------------------------ stepper ------------------------------ */
export function Stepper({ steps, current }: { steps: string[]; current: number }) {
  return (
    <div className="stepper">
      {steps.map((label, index) => {
        const done = index < current;
        const active = index === current;
        return (
          <span key={label} style={{ display: "inline-flex", alignItems: "center" }}>
            {index > 0 ? <span className={`step-line${done ? " done" : ""}`} /> : null}
            <span className={`step${active ? " active" : ""}${done ? " done" : ""}`}>
              <span className="step-dot">{done ? <IconCheckGlyph /> : index + 1}</span>
              <span className="step-label">{label}</span>
            </span>
          </span>
        );
      })}
    </div>
  );
}

function IconCheckGlyph() {
  return (
    <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
      <path d="m5 12.5 4.5 4.5L19 7" />
    </svg>
  );
}

/* ------------------------------- modal ------------------------------- */
export function ConfirmDialog({
  open,
  title,
  body,
  confirmLabel,
  confirmKind = "primary",
  busy = false,
  onConfirm,
  onCancel,
}: {
  open: boolean;
  title: string;
  body: ReactNode;
  confirmLabel: string;
  confirmKind?: "primary" | "success" | "danger" | "warning";
  busy?: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}) {
  useEffect(() => {
    if (!open) return;
    const handler = (event: KeyboardEvent) => {
      if (event.key === "Escape" && !busy) onCancel();
    };
    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, [open, busy, onCancel]);

  if (!open) return null;
  return (
    <div className="modal-backdrop" onClick={onCancel} role="presentation">
      <div
        className="modal"
        role="dialog"
        aria-modal="true"
        aria-label={title}
        onClick={(event) => event.stopPropagation()}
      >
        <h3 className="modal-title">{title}</h3>
        <div className="modal-body">{body}</div>
        <div className="modal-actions">
          <button className="btn btn-secondary" onClick={onCancel} disabled={busy}>
            Cancel
          </button>
          <button className={`btn btn-${confirmKind}`} onClick={onConfirm} disabled={busy} autoFocus>
            {busy ? "Working…" : confirmLabel}
          </button>
        </div>
      </div>
    </div>
  );
}

/* --------------------------- pagination ------------------------------ */
export function TablePager({
  total,
  limit,
  offset,
  onPage,
}: {
  total: number;
  limit: number;
  offset: number;
  onPage: (offset: number) => void;
}) {
  const from = total === 0 ? 0 : offset + 1;
  const to = Math.min(offset + limit, total);
  return (
    <div className="table-footer">
      <span className="num">
        Showing {from}–{to} of {total}
      </span>
      <span style={{ display: "flex", gap: 8 }}>
        <button className="btn btn-secondary btn-sm" disabled={offset === 0} onClick={() => onPage(Math.max(0, offset - limit))}>
          ← Prev
        </button>
        <button className="btn btn-secondary btn-sm" disabled={to >= total} onClick={() => onPage(offset + limit)}>
          Next →
        </button>
      </span>
    </div>
  );
}

/* --------------------------- chart tooltip --------------------------- */
export function ChartTooltip({
  active,
  payload,
  label,
  labelFormatter,
}: {
  active?: boolean;
  payload?: { name?: string; value?: number | string; color?: string; dataKey?: string | number }[];
  label?: string | number;
  labelFormatter?: (label: string | number) => string;
}) {
  if (!active || !payload || payload.length === 0) return null;
  return (
    <div className="chart-tooltip">
      {label !== undefined ? <div className="tt-title">{labelFormatter ? labelFormatter(label) : label}</div> : null}
      {payload.map((entry, index) => (
        <div key={entry.dataKey ?? index} className="tt-row">
          <span className="tt-dot" style={{ background: entry.color }} />
          <span className="tt-label">{entry.name}</span>
          <span className="tt-value">{typeof entry.value === "number" ? entry.value.toLocaleString() : entry.value}</span>
        </div>
      ))}
    </div>
  );
}

/* ------------------------------ banners ------------------------------ */
export function InfoBanner({ children, kind = "info" }: { children: ReactNode; kind?: "info" | "success" | "warning" | "error" }) {
  const Icon = kind === "success" ? IconCheckCircle : kind === "error" ? IconXCircle : kind === "warning" ? IconAlertTriangle : IconInfo;
  const className = kind === "error" ? "state-error" : `state-${kind}`;
  return (
    <div className={className} role={kind === "error" ? "alert" : undefined} style={{ display: "flex", gap: 10, alignItems: "flex-start" }}>
      <span className="toast-icon" style={{ display: "inline-flex", marginTop: 1, flexShrink: 0 }}>
        <Icon size={16} />
      </span>
      <div>{children}</div>
    </div>
  );
}

export function ToastIcon({ kind }: { kind: "success" | "error" | "info" }) {
  const Icon = kind === "success" ? IconCheckCircle : kind === "error" ? IconXCircle : IconInfo;
  const color = kind === "success" ? "var(--success)" : kind === "error" ? "var(--danger)" : "var(--primary)";
  return (
    <span className="toast-icon" style={{ color }}>
      <Icon size={16} />
    </span>
  );
}

export { IconX as ToastDismissIcon };
