/**
 * Module 6 — Knowledge Graph.
 * Interactive visualization built ONLY from GET /api/graph (customers,
 * their source records, membership edges and stored candidate edges).
 * Deterministic cluster layout; zoom/pan/select via React Flow; supports
 * ?customer=<id> deep links from Customer 360 (server-filtered subgraph).
 */

import { useMemo, useState } from "react";
import type { CSSProperties } from "react";
import { Link, useSearchParams } from "react-router-dom";
import {
  Background,
  BackgroundVariant,
  Controls,
  Handle,
  Position,
  ReactFlow,
  type Edge,
  type Node,
  type NodeProps,
} from "@xyflow/react";
import { getGraph } from "../api/services";
import { useApi } from "../hooks/useApi";
import { useChartTheme } from "../hooks/theme";
import type { GraphData, GraphNode } from "../types/api";
import {
  Badge,
  Card,
  EmptyState,
  ErrorState,
  LoadingBlock,
  SearchInput,
  formatScore,
} from "../components/ui/primitives";
import { IconExternal, IconGraph, IconRotate, IconX } from "../components/layout/icons";

/* --------------------------- custom nodes --------------------------- */
type TGData = { label: string; sub?: string; dim: boolean; selected: boolean };
type TGNode = Node<TGData, "customer" | "record">;

/* Edge attachment points — required by React Flow for edges to render.
   Styled invisible: the connection line meets the node edge directly. */
const handleStyle = { width: 6, height: 6, opacity: 0 } as const;

function CustomerNode({ data }: NodeProps<TGNode>) {
  return (
    <div
      className={`graph-node-customer${data.selected ? " selected" : ""}`}
      style={{ "--node-opacity": data.dim ? 0.18 : 1 } as CSSProperties}
    >
      <Handle type="target" position={Position.Top} style={handleStyle} />
      <Handle type="source" position={Position.Bottom} style={handleStyle} />
      <div className="gnc-name">{data.label}</div>
      {data.sub ? <div className="gnc-sub">{data.sub}</div> : null}
    </div>
  );
}

function RecordNode({ data }: NodeProps<TGNode>) {
  return (
    <div
      className={`graph-node-record${data.selected ? " selected" : ""}`}
      style={{ "--node-opacity": data.dim ? 0.18 : 1 } as CSSProperties}
    >
      <Handle type="target" position={Position.Top} style={handleStyle} />
      <Handle type="source" position={Position.Bottom} style={handleStyle} />
      <div className="gnr-kind">source record</div>
      <div style={{ fontWeight: 600 }}>{data.label}</div>
      {data.sub ? (
        <div className="mono" style={{ color: "var(--text-muted)", marginTop: 2 }}>
          {data.sub}
        </div>
      ) : null}
    </div>
  );
}

const nodeTypes = { customer: CustomerNode, record: RecordNode };

/* ----------------------------- layout -------------------------------- */
function buildFlowGraph(
  graph: GraphData,
  query: string,
  showMembers: boolean,
  showCandidates: boolean,
  selectedId: string | null,
  palette: { border: string; surface: string; textMuted: string; success: string; danger: string; warning: string },
) {
  const nodes: TGNode[] = [];
  const edges: Edge[] = [];
  const q = query.trim().toLowerCase();

  const customerNodes = graph.nodes.filter((node) => node.kind === "customer");
  const recordNodes = graph.nodes.filter((node) => node.kind === "record");

  const recordsByCustomer = new Map<number, GraphNode[]>();
  const recordCustomerOf = new Map<string, number>();
  for (const edge of graph.edges) {
    if (edge.kind !== "member") continue;
    const customerId = Number(edge.target.replace("customer-", ""));
    recordCustomerOf.set(edge.source, customerId);
  }
  for (const record of recordNodes) {
    const owner = recordCustomerOf.get(record.id);
    if (owner === undefined) continue;
    const list = recordsByCustomer.get(owner) ?? [];
    list.push(record);
    recordsByCustomer.set(owner, list);
  }

  // Neighbourhood of the selected node for focus highlighting.
  const neighbors = new Set<string>();
  if (selectedId) {
    neighbors.add(selectedId);
    for (const edge of graph.edges) {
      if (edge.source === selectedId) neighbors.add(edge.target);
      if (edge.target === selectedId) neighbors.add(edge.source);
    }
  }

  // Ellipse ring: records sit beside/above/below the customer node without
  // overlapping it, so membership and duplicate edges stay readable.
  const CLUSTER_W = 700;
  const CLUSTER_H = 380;
  const RX = 335;
  const RY = 150;
  const perRow = Math.max(1, Math.floor(1200 / CLUSTER_W));

  const dim = (label: string, id: string) => {
    if (selectedId) return !neighbors.has(id);
    return q.length > 0 && !label.toLowerCase().includes(q);
  };

  customerNodes.forEach((customer, index) => {
    const col = index % perRow;
    const row = Math.floor(index / perRow);
    const cx = col * CLUSTER_W + 200;
    const cy = row * CLUSTER_H + 160;
    nodes.push({
      id: customer.id,
      type: "customer",
      position: { x: cx - 80, y: cy - 24 },
      data: {
        label: customer.label,
        sub: `${customer.member_count ?? 0} record(s)`,
        dim: dim(customer.label, customer.id),
        selected: selectedId === customer.id,
      },
    });

    const members = recordsByCustomer.get(customer.customer_id ?? -1) ?? [];
    members.forEach((member, memberIndex) => {
      const angle = (2 * Math.PI * memberIndex) / Math.max(members.length, 1);
      nodes.push({
        id: member.id,
        type: "record",
        position: {
          x: cx + Math.cos(angle) * RX - 100,
          y: cy + Math.sin(angle) * RY - 18,
        },
        data: {
          label: member.label,
          sub: member.batch_identifier ?? undefined,
          dim: dim(member.label, member.id),
          selected: selectedId === member.id,
        },
      });
    });
  });

  const nodeIds = new Set(nodes.map((node) => node.id));
  for (const edge of graph.edges) {
    if (edge.kind === "member") {
      if (!showMembers || !nodeIds.has(edge.source) || !nodeIds.has(edge.target)) continue;
      const dimmed = selectedId !== null && !(neighbors.has(edge.source) && neighbors.has(edge.target));
      edges.push({
        id: edge.id,
        source: edge.source,
        target: edge.target,
        // Dimming is handled by opacity below; the stroke stays the border color.
        style: { stroke: palette.border, width: 1.5, opacity: dimmed ? 0.25 : 0.9 },
        label: "member of",
        labelShowBg: true,
        labelBgStyle: { fill: palette.surface, fillOpacity: dimmed ? 0.4 : 0.92 },
        labelBgPadding: [4, 2] as [number, number],
        labelBgBorderRadius: 4,
        labelStyle: { fill: palette.textMuted, fontSize: 10 },
      });
    } else {
      if (!showCandidates || !nodeIds.has(edge.source) || !nodeIds.has(edge.target)) continue;
      const color =
        edge.decision_status === "auto_merged"
          ? palette.success
          : edge.decision_status === "rejected"
            ? palette.danger
            : palette.warning;
      const dimmed = selectedId !== null && !(neighbors.has(edge.source) && neighbors.has(edge.target));
      edges.push({
        id: edge.id,
        source: edge.source,
        target: edge.target,
        style: { stroke: color, width: 1.6, strokeDasharray: "5 3", opacity: dimmed ? 0.2 : 1 },
        label: `duplicate ${edge.score !== null ? formatScore(edge.score) : ""}`.trim(),
        labelShowBg: true,
        labelBgStyle: { fill: palette.surface, fillOpacity: dimmed ? 0.4 : 0.94 },
        labelBgPadding: [4, 2] as [number, number],
        labelBgBorderRadius: 4,
        labelStyle: { fill: color, fontSize: 10, fontWeight: 600 },
      });
    }
  }

  return { nodes, edges };
}

/* ----------------------------- page ----------------------------------- */
export function GraphPage() {
  const [query, setQuery] = useState("");
  const [showMembers, setShowMembers] = useState(true);
  const [showCandidates, setShowCandidates] = useState(true);
  const [selected, setSelected] = useState<GraphNode | null>(null);
  const [searchParams, setSearchParams] = useSearchParams();
  const focusCustomer = searchParams.get("customer");
  const palette = useChartTheme();

  const graph = useApi(
    () => getGraph(focusCustomer ? { include_records: true, customer_id: Number(focusCustomer) } : { include_records: true }),
    [focusCustomer],
  );

  const flow = useMemo(
    () =>
      graph.data
        ? buildFlowGraph(graph.data, query, showMembers, showCandidates, selected?.id ?? null, palette)
        : { nodes: [] as TGNode[], edges: [] as Edge[] },
    [graph.data, query, showMembers, showCandidates, selected, palette],
  );

  const counts = useMemo(() => {
    if (!graph.data) return null;
    const customers = graph.data.nodes.filter((node) => node.kind === "customer").length;
    const records = graph.data.nodes.filter((node) => node.kind === "record").length;
    const memberEdges = graph.data.edges.filter((edge) => edge.kind === "member").length;
    const candidateEdges = graph.data.edges.filter((edge) => edge.kind === "candidate").length;
    return { customers, records, memberEdges, candidateEdges };
  }, [graph.data]);

  function clearFocus() {
    setSearchParams({});
    setSelected(null);
  }

  return (
    <div>
      <div className="page-header">
        <div>
          <h1 className="page-title">Knowledge Graph</h1>
          <div className="page-subtitle">
            Unified customers, their contributing source records and stored duplicate links. The
            graph is assembled exclusively from real database relationships — nothing is invented.
          </div>
        </div>
        {focusCustomer ? (
          <button className="btn btn-ghost btn-sm" onClick={clearFocus}>
            <IconX size={13} /> Clear customer focus (#{focusCustomer})
          </button>
        ) : null}
      </div>

      <Card style={{ marginBottom: 14 }}>
        <div className="card-pad" style={{ paddingBottom: 0 }}>
          <div className="filter-bar" style={{ marginBottom: 4 }}>
            <SearchInput
              value={query}
              onChange={setQuery}
              placeholder="Search customers / records — others are dimmed…"
              ariaLabel="Search graph"
            />
            <label className="checkbox-label">
              <input type="checkbox" checked={showMembers} onChange={(event) => setShowMembers(event.target.checked)} />
              Membership edges
            </label>
            <label className="checkbox-label">
              <input
                type="checkbox"
                checked={showCandidates}
                onChange={(event) => setShowCandidates(event.target.checked)}
              />
              Duplicate links
            </label>
            {counts ? (
              <span className="graph-legend" style={{ marginLeft: "auto" }}>
                <span className="legend-item">
                  <span className="legend-dot" style={{ background: "#16304f", border: "1.5px solid var(--primary)" }} />
                  Customer · <b className="num">{counts.customers}</b>
                </span>
                <span className="legend-item">
                  <span className="legend-dot" style={{ background: "var(--surface-3)", border: "1px solid var(--border-strong)" }} />
                  Source record · <b className="num">{counts.records}</b>
                </span>
                <span className="legend-item">
                  <span className="legend-dot" style={{ background: "var(--border-strong)" }} />
                  Member · <b className="num">{counts.memberEdges}</b>
                </span>
                <span className="legend-item">
                  <span className="legend-dot" style={{ background: "var(--warning)" }} />
                  Duplicate · <b className="num">{counts.candidateEdges}</b>
                </span>
              </span>
            ) : null}
          </div>
        </div>
      </Card>

      {graph.loading && !graph.data ? (
        <LoadingBlock label="Loading graph…" />
      ) : graph.error ? (
        <ErrorState error={graph.error} onRetry={graph.reload} />
      ) : graph.data && graph.data.nodes.length === 0 ? (
        <Card>
          <EmptyState
            icon={<IconGraph size={22} />}
            title="No graph data yet"
            hint="Profiles appear here after matches are accepted in the Review Queue. Records and duplicate links come from real stored relationships."
            action={
              <Link to="/reviews" className="btn btn-primary btn-sm">
                Go to review queue
              </Link>
            }
          />
        </Card>
      ) : graph.data ? (
        <div className="graph-layout">
          <div className="graph-wrap">
            <ReactFlow
              nodes={flow.nodes}
              edges={flow.edges}
              nodeTypes={nodeTypes}
              fitView
              fitViewOptions={{ padding: 0.18 }}
              minZoom={0.2}
              proOptions={{ hideAttribution: true }}
              onNodeClick={(_, node) => {
                const found = graph.data?.nodes.find((entry) => entry.id === node.id) ?? null;
                setSelected(found);
              }}
              onPaneClick={() => setSelected(null)}
            >
              <Background variant={BackgroundVariant.Dots} gap={22} size={1.6} color={palette.border} />
              <Controls showInteractive={false} />
            </ReactFlow>
          </div>

          <Card className="card-pad">
            <div className="card-title" style={{ marginBottom: 10 }}>
              Node details
            </div>
            {selected ? (
              <div>
                <div style={{ fontWeight: 700, fontSize: 15, color: "var(--text)", wordBreak: "break-word" }}>{selected.label}</div>
                <div style={{ margin: "8px 0", display: "flex", gap: 6, flexWrap: "wrap" }}>
                  <Badge kind={selected.kind === "customer" ? "accent" : "muted"}>
                    {selected.kind === "customer" ? "Unified customer" : "Source record"}
                  </Badge>
                  {selected.status ? <Badge kind={selected.status === "active" ? "success" : "muted"}>{selected.status}</Badge> : null}
                  {selected.member_count !== null && selected.member_count !== undefined ? (
                    <Badge kind="purple">{selected.member_count} record(s)</Badge>
                  ) : null}
                  {selected.batch_identifier ? <Badge kind="info">{selected.batch_identifier}</Badge> : null}
                </div>
                <div className="kv-grid">
                  <div>
                    <div className="kv-label">Node id</div>
                    <div className="kv-value mono">{selected.id}</div>
                  </div>
                  {selected.customer_id ? (
                    <div>
                      <div className="kv-label">Profile</div>
                      <div className="kv-value num">#{selected.customer_id}</div>
                    </div>
                  ) : null}
                  {selected.record_id ? (
                    <div>
                      <div className="kv-label">Record id</div>
                      <div className="kv-value num">#{selected.record_id}</div>
                    </div>
                  ) : null}
                </div>
                {selected.customer_id ? (
                  <Link to={`/profiles/${selected.customer_id}`} className="btn btn-primary btn-sm" style={{ marginTop: 14 }}>
                    <IconExternal size={13} /> Open Customer 360
                  </Link>
                ) : null}
              </div>
            ) : (
              <EmptyState title="Click a node" hint="Details and navigation appear here. Click empty canvas to clear the focus." />
            )}
            <hr className="divider" />
            <div className="card-hint" style={{ display: "flex", alignItems: "center", gap: 7 }}>
              <IconRotate size={12} /> Drag to pan, scroll to zoom, drag nodes to rearrange clusters.
            </div>
          </Card>
        </div>
      ) : null}
    </div>
  );
}
