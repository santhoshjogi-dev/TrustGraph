/**
 * Module 8 — Settings.
 * Read-only presentation of the real configuration values exposed by
 * GET /api/config plus live system status. Nothing here pretends to be
 * editable — configuration is fixed in backend/app/config.py for this release.
 */

import { getConfig, getHealth } from "../api/services";
import { useApi } from "../hooks/useApi";
import {
  Badge,
  Card,
  CardHead,
  ErrorState,
  SkeletonPage,
} from "../components/ui/primitives";
import { IconCheckCircle, IconDatabase, IconLayers, IconShield, IconXCircle } from "../components/layout/icons";

export function SettingsPage() {
  const config = useApi(getConfig, []);
  const health = useApi(getHealth, []);

  if (config.error) return <ErrorState error={config.error} onRetry={config.reload} />;
  if (config.loading && !config.data) return <SkeletonPage />;
  if (!config.data) return null;

  const data = config.data;
  const weights = Object.entries(data.match_weights);
  const decisionLabels: Record<string, string> = {
    merged: "merged — Accept Match",
    not_same: "not_same — Reject Match",
    needs_more_info: "needs_more_info — Keep Separate",
  };
  const healthOk = health.data?.status === "ok";

  return (
    <div>
      <div className="page-header">
        <div>
          <h1 className="page-title">Settings</h1>
          <div className="page-subtitle">
            Live system information and the matching configuration actually in effect. Values are
            read-only in this release — they are defined in backend/app/config.py and exposed by
            GET /api/config.
          </div>
        </div>
        <div className="page-actions">
          <span className="badge badge-muted">
            <IconShield size={12} /> Read-only release
          </span>
        </div>
      </div>

      {/* Live status strip */}
      <Card className="card-pad section-gap" style={{ display: "flex", gap: 18, alignItems: "center", flexWrap: "wrap" }}>
        <span className="kpi-icon" style={healthOk ? { background: "var(--success-soft)", color: "var(--success)" } : { background: "var(--danger-soft)", color: "var(--danger)" }}>
          {healthOk ? <IconCheckCircle size={18} /> : <IconXCircle size={18} />}
        </span>
        <div>
          <div className="card-title">
            {health.loading ? "Checking backend…" : healthOk ? "All systems operational" : "Backend unreachable"}
          </div>
          <div className="card-hint">
            {health.data
              ? `${health.data.service} v${health.data.version} · database: ${health.data.database}`
              : "Cannot reach GET /api/health — is the backend running on port 8000?"}
          </div>
        </div>
        <div style={{ marginLeft: "auto", display: "flex", gap: 8, flexWrap: "wrap" }}>
          <Badge kind={healthOk ? "success" : "danger"}>{healthOk ? "API online" : "API offline"}</Badge>
          <Badge kind="info">
            <IconDatabase size={11} /> {data.database_engine}
          </Badge>
        </div>
      </Card>

      <div className="settings-columns">
        <Card>
          <CardHead title="Application" hint="GET /api/health" />
          <div className="card-pad">
            <div className="kv-grid">
              <InfoBlock label="Service" value={health.data?.service ?? data.api_title} />
              <InfoBlock label="Version" value={health.data?.version ?? data.api_version} />
              <InfoBlock label="API status" value={healthOk ? "Online" : (health.data?.status ?? "Unknown")} badge={healthOk ? "success" : "danger"} />
              <InfoBlock label="Database" value={health.data?.database ?? "—"} />
              <InfoBlock label="Engine" value={data.database_engine} />
            </div>
          </div>
        </Card>

        <Card>
          <CardHead title="Matching weights" hint="Missing fields are excluded and the remaining weights renormalized" />
          <div className="card-pad">
            {weights.map(([field, weight]) => (
              <div className="weight-row" key={field}>
                <div className="weight-head">
                  <span className="weight-name">{field.replace("_", " ")}</span>
                  <span className="weight-value">
                    {weight.toFixed(2)} ({Math.round(weight * 100)}%)
                  </span>
                </div>
                <div className="progress">
                  <div className="progress-fill" style={{ width: `${weight * 100}%`, background: "var(--primary)" }} />
                </div>
              </div>
            ))}
          </div>
        </Card>

        <Card>
          <CardHead title="Matching thresholds & safety" hint="Applied by the engine, shown here verbatim" />
          <div className="card-pad">
            <div className="kv-grid">
              <InfoBlock label="Auto match ≥" value={String(data.thresholds.auto_merge)} />
              <InfoBlock label="Human review ≥" value={String(data.thresholds.review)} />
              <InfoBlock label="Below review cutoff" value="kept separate (counted, not stored)" />
              <InfoBlock label="Max block size" value={`${data.max_block_size} records`} />
              <InfoBlock label="Name prefix blocking" value={`${data.name_prefix_length} characters`} />
            </div>
            <div style={{ marginTop: 12, fontSize: 12.5, color: "var(--text-muted)", lineHeight: 1.55 }}>
              Conflicting non-empty tax IDs and single-field evidence always block automatic
              merging, regardless of the score.
            </div>
          </div>
        </Card>

        <Card>
          <CardHead title="Data sources" hint="Upload limits enforced before parsing" />
          <div className="card-pad">
            <div className="kv-grid">
              <InfoBlock label="Max upload size" value={`${data.max_upload_size_mb} MB`} />
              <InfoBlock label="Allowed types" value={data.allowed_upload_extensions.join(", ")} />
              <InfoBlock label="Duplicate protection" value="byte-identical re-uploads rejected (409)" />
            </div>
          </div>
        </Card>

        <Card>
          <CardHead title="Review decision vocabulary" hint="POST /api/reviews/candidates/{id}/decision" />
          <div className="card-pad">
            <div className="kv-grid">
              {data.decision_values.map((value) => (
                <InfoBlock key={value} label={value} value={decisionLabels[value] ?? value} />
              ))}
            </div>
            <div style={{ marginTop: 12, fontSize: 12.5, color: "var(--text-muted)", lineHeight: 1.55, display: "flex", gap: 8 }}>
              <span style={{ flexShrink: 0, display: "inline-flex" }}>
                <IconLayers size={14} />
              </span>
              <span>
                One decision per candidate is final (database-level unique constraint); accepted
                matches merge records into unified profiles.
              </span>
            </div>
          </div>
        </Card>

        <Card>
          <CardHead title="Development access" hint="How this frontend reaches the API" />
          <div className="card-pad">
            <div className="kv-grid">
              <InfoBlock label="Backend API" value="http://localhost:8000 (Swagger: /docs)" mono />
              <InfoBlock label="Frontend dev server" value="http://localhost:5173 (proxies /api)" mono />
              <InfoBlock label="CORS origins" value="http://localhost:5173, http://127.0.0.1:5173" mono />
            </div>
          </div>
        </Card>
      </div>
    </div>
  );
}

function InfoBlock({ label, value, badge, mono }: { label: string; value: string; badge?: "success" | "danger"; mono?: boolean }) {
  return (
    <div>
      <div className="kv-label">{label}</div>
      <div className={`kv-value${mono ? " mono" : ""}`} style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
        {value}
        {badge ? <Badge kind={badge}>{badge === "success" ? "healthy" : "down"}</Badge> : null}
      </div>
    </div>
  );
}
