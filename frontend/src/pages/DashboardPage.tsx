/**
 * Module 1 — Executive Dashboard, restyled to the reference "KPI Insights"
 * composition: large heading, two rows of four KPI tiles, and two bottom
 * analytics panels (gradient area chart + purple bars with a semicircular
 * gauge). Every figure comes from GET /api/stats/overview (real database
 * aggregates); an empty database renders honest empty states, never
 * synthetic numbers. Percentages are computed client-side from those
 * aggregates.
 */

import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  Cell,
  ResponsiveContainer,
  Tooltip,
  XAxis,
} from "recharts";
import { getStatsOverview } from "../api/services";
import { useApi } from "../hooks/useApi";
import { useChartTheme } from "../hooks/theme";
import { SemiGauge } from "../components/dashboard/SemiGauge";
import {
  Card,
  ChartTooltip,
  EmptyState,
  ErrorState,
  MetricCard,
  SkeletonPage,
} from "../components/ui/primitives";
import { Link } from "react-router-dom";
import {
  IconCheckCircle,
  IconDatabase,
  IconInbox,
  IconMatch,
  IconMerge,
  IconProfile,
  IconShield,
  IconTrendUp,
  IconUpload,
} from "../components/layout/icons";

/* Icon tile colors from the reference palette: turquoise, magenta, golden
   yellow, purple, orange (repeats are fine — the reference repeats too). */
const ICON_TURQUOISE = "linear-gradient(135deg, #2dd4bf, #0d9488)";
const ICON_MAGENTA = "linear-gradient(135deg, #ec4899, #c026d3)";
const ICON_GOLD = "linear-gradient(135deg, #fbbf24, #f59e0b)";
const ICON_PURPLE = "linear-gradient(135deg, #8b5cf6, #6d28d9)";
const ICON_ORANGE = "linear-gradient(135deg, #fb923c, #ea580c)";
const ICON_CYAN = "linear-gradient(135deg, #22d3ee, #0891b2)";

const STATUS_LABELS: Record<string, string> = {
  auto_merged: "Auto-merged",
  rejected: "Rejected",
  review: "Kept separate",
  pending: "Pending",
};

/** Percentage helper — 0 when there is no denominator yet (empty database). */
function share(part: number, total: number): number {
  return total > 0 ? Math.round((part / total) * 100) : 0;
}

export function DashboardPage() {
  const stats = useApi(getStatsOverview, []);
  const palette = useChartTheme();

  if (stats.loading) return <SkeletonPage />;
  if (stats.error) return <ErrorState error={stats.error} onRetry={stats.reload} />;
  if (!stats.data) return null;

  const data = stats.data;
  const growth = data.growth_series.map((point) => ({
    ...point,
    batch: point.batch_identifier.replace("IMP-", ""),
  }));

  // Candidates by decision status, drawn ascending like the reference bars.
  const statusRows = Object.entries(data.candidates_by_decision_status)
    .map(([key, value]) => ({ name: STATUS_LABELS[key] ?? key, value }))
    .sort((a, b) => a.value - b.value);

  const qualityPct = share(data.valid_records, data.source_records);
  const autoMatchPct = share(data.auto_match_candidates, data.candidates_total);
  const resolutionPct = share(data.completed_reviews, data.candidates_total);

  return (
    <div>
      <h1 className="dash-title">TrustGraph KPI Insights</h1>

      {/* KPI rows — 4 + 4 equal tiles */}
      <div className="kpi-grid">
        <MetricCard
          label="Source Records"
          value={<span className="num">{data.source_records.toLocaleString()}</span>}
          icon={<IconDatabase size={19} />}
          accent={ICON_TURQUOISE}
          to="/data-sources"
        />
        <MetricCard
          label="Unified Customers"
          value={<span className="num">{data.unified_customers.toLocaleString()}</span>}
          icon={<IconMerge size={19} />}
          accent={ICON_MAGENTA}
          to="/profiles"
        />
        <MetricCard
          label="Match Candidates"
          value={<span className="num">{data.candidates_total.toLocaleString()}</span>}
          icon={<IconMatch size={19} />}
          accent={ICON_GOLD}
          to="/matching"
        />
        <MetricCard
          label="Pending Reviews"
          value={<span className="num">{data.pending_reviews.toLocaleString()}</span>}
          icon={<IconProfile size={19} />}
          accent={ICON_PURPLE}
          to="/reviews"
        />

        <MetricCard
          label="Import Batches"
          value={<span className="num">{data.import_batches.toLocaleString()}</span>}
          icon={<IconUpload size={19} />}
          accent={ICON_ORANGE}
          to="/data-sources"
        />
        <MetricCard
          label="Data Quality"
          value={<span className="num">{qualityPct}%</span>}
          icon={<IconShield size={19} />}
          accent={ICON_CYAN}
          to="/data-sources"
        />
        <MetricCard
          label="Auto-Match Rate"
          value={<span className="num">{autoMatchPct}%</span>}
          icon={<IconTrendUp size={19} />}
          accent={ICON_TURQUOISE}
          to="/matching"
        />
        <MetricCard
          label="Completed Reviews"
          value={<span className="num">{data.completed_reviews.toLocaleString()}</span>}
          icon={<IconCheckCircle size={19} />}
          accent={ICON_GOLD}
          to="/reviews"
        />
      </div>

      {/* Bottom analytics — gradient area chart + bars with gauge */}
      <div className="analytics-grid">
        <div className="panel">
          <div className="panel-title">Data Growth</div>
          <div className="panel-hint">Cumulative valid records after each import batch</div>
          <div className="panel-body">
            {growth.length === 0 ? (
              <EmptyState
                icon={<IconInbox size={24} />}
                title="No imports yet"
                hint="Growth appears after the first import batch on the Data Sources page."
              />
            ) : (
              <ResponsiveContainer width="100%" height="100%">
                <AreaChart data={growth} margin={{ top: 12, right: 12, bottom: 4, left: 4 }}>
                  <defs>
                    <linearGradient id="tgGrowthFill" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="0%" stopColor={palette.series[0]} stopOpacity={0.72} />
                      <stop offset="100%" stopColor={palette.series[0]} stopOpacity={0.05} />
                    </linearGradient>
                  </defs>
                  {/* hidden "point" scale anchors the first/last point at the panel edges */}
                  <XAxis dataKey="batch" scale="point" hide padding={{ left: 8, right: 8 }} />
                  <Tooltip
                    content={<ChartTooltip labelFormatter={(label) => `Batch ${String(label)}`} />}
                    cursor={{ stroke: palette.border }}
                  />
                  <Area
                    type="monotone"
                    dataKey="cumulative_records"
                    name="Cumulative records"
                    stroke={palette.series[0]}
                    strokeWidth={2.4}
                    fill="url(#tgGrowthFill)"
                    activeDot={{ r: 4.5 }}
                  />
                </AreaChart>
              </ResponsiveContainer>
            )}
          </div>
        </div>

        <div className="panel">
          <div className="panel-title">Matching Outcomes</div>
          <div className="panel-hint">Candidates by decision status · gauge: share resolved</div>
          <div className="panel-body panel-body-outcomes">
            {data.candidates_total === 0 ? (
              <EmptyState
                icon={<IconInbox size={24} />}
                title="No matching run yet"
                hint="Run the matching engine from the Matching Workspace to populate outcomes."
              />
            ) : (
              <div className="outcome-flex">
                <div className="outcome-bars">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={statusRows} margin={{ top: 14, right: 6, bottom: 0, left: 6 }}>
                      <defs>
                        <linearGradient id="tgBarFill" x1="0" y1="0" x2="0" y2="1">
                          <stop offset="0%" stopColor="#a78bfa" />
                          <stop offset="100%" stopColor="#6d5ef0" />
                        </linearGradient>
                      </defs>
                      <Tooltip content={<ChartTooltip />} cursor={{ fill: palette.grid, opacity: 0.5 }} />
                      <Bar dataKey="value" name="Candidates" radius={[7, 7, 0, 0]} maxBarSize={44}>
                        {statusRows.map((entry) => (
                          <Cell key={entry.name} fill="url(#tgBarFill)" />
                        ))}
                      </Bar>
                    </BarChart>
                  </ResponsiveContainer>
                </div>
                <div className="outcome-gauge">
                  <SemiGauge value={resolutionPct} caption="of candidates resolved" />
                </div>
              </div>
            )}
          </div>
        </div>
      </div>

      {data.source_records === 0 && data.import_batches === 0 ? (
        <Card className="card-pad" style={{ marginTop: 16 }}>
          <EmptyState
            icon={<IconInbox size={24} />}
            title="No data yet"
            hint="Import the sample CRM/ERP CSV files from backend/sample_data on the Data Sources page, run matching, and every tile above fills with real numbers."
            action={
              <Link to="/data-sources" className="btn btn-primary">
                Import your first file
              </Link>
            }
          />
        </Card>
      ) : null}
    </div>
  );
}
