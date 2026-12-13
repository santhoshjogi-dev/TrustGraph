/**
 * Persistent application shell:
 *  - deep-navy collapsible sidebar (240px ↔ 72px, drawer on mobile) with
 *    grouped navigation and a live pending-review counter,
 *  - compact top bar with breadcrumbs, global search (⌘K palette over real
 *    API data), API health, theme switcher and reviewer identity,
 *  - the global toast stack.
 */

import { useEffect, useMemo, useRef, useState } from "react";
import type { JSX } from "react";
import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { getHealth, getReviewQueue, listBatches, listProfiles } from "../../api/services";
import { useApi } from "../../hooks/useApi";
import { useToasts, dismissToast } from "../../hooks/toast";
import { useTheme } from "../../hooks/theme";
import { ToastDismissIcon, ToastIcon } from "../ui/primitives";
import {
  BrandLogo,
  IconAudit,
  IconChevron,
  IconCommand,
  IconDashboard,
  IconDatabase,
  IconFile,
  IconGraph,
  IconMatch,
  IconMenu,
  IconMonitor,
  IconMoon,
  IconPanelLeft,
  IconProfile,
  IconReview,
  IconSearch,
  IconSettings,
  IconSun,
  IconUpload,
  IconUser,
} from "./icons";

const NAV_GROUPS: { label: string; items: { to: string; label: string; icon: typeof IconDashboard; end?: boolean; pendingBadge?: boolean }[] }[] = [
  {
    label: "Intelligence",
    items: [
      { to: "/", label: "Overview", icon: IconDashboard, end: true },
      { to: "/data-sources", label: "Data Sources", icon: IconUpload },
    ],
  },
  {
    label: "Resolution",
    items: [
      { to: "/matching", label: "Matching Workspace", icon: IconMatch },
      { to: "/reviews", label: "Review Queue", icon: IconReview, pendingBadge: true },
    ],
  },
  {
    label: "Customers",
    items: [
      { to: "/profiles", label: "Customer Profiles", icon: IconProfile },
      { to: "/graph", label: "Knowledge Graph", icon: IconGraph },
    ],
  },
  {
    label: "System",
    items: [
      { to: "/audit", label: "Audit Logs", icon: IconAudit },
      { to: "/settings", label: "Settings", icon: IconSettings },
    ],
  },
];

const TITLES: Record<string, { section: string; title: string }> = {
  "/": { section: "Overview", title: "KPI Insights" },
  "/data-sources": { section: "Data Sources", title: "Data Sources & Import" },
  "/matching": { section: "Matching", title: "Customer Matching Workspace" },
  "/reviews": { section: "Review", title: "Human Review Queue" },
  "/profiles": { section: "Profiles", title: "Customer 360" },
  "/graph": { section: "Knowledge Graph", title: "Knowledge Graph" },
  "/audit": { section: "Audit", title: "Audit Logs" },
  "/settings": { section: "Settings", title: "Settings" },
};

const REVIEWER_STORAGE_KEY = "trustgraph.reviewer";
const REVIEWER_EVENT = "trustgraph:reviewer";

function readReviewer(): string {
  return window.localStorage.getItem(REVIEWER_STORAGE_KEY) ?? "";
}

/* ============================== shell ================================ */

export function AppLayout() {
  const location = useLocation();
  const [collapsed, setCollapsed] = useState(() => window.localStorage.getItem("trustgraph.sidebar") === "collapsed");
  const [mobileOpen, setMobileOpen] = useState(false);
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [userMenuOpen, setUserMenuOpen] = useState(false);
  const toasts = useToasts();
  // Re-fetch on every navigation: the layout never remounts, so without the
  // location dep the pending-review badge and health pill would go stale
  // after decisions are recorded elsewhere in the app.
  const health = useApi(getHealth, [location.pathname]);
  const reviewQueue = useApi(() => getReviewQueue({ limit: 1, decision_status: "pending" }), [location.pathname]);
  const pendingReviews = reviewQueue.data?.counts?.pending ?? 0;
  const { pref, setPref } = useTheme();
  const navigate = useNavigate();
  const [reviewer, setReviewer] = useState(readReviewer);

  useEffect(() => {
    const sync = () => setReviewer(readReviewer());
    window.addEventListener(REVIEWER_EVENT, sync);
    window.addEventListener("storage", sync);
    return () => {
      window.removeEventListener(REVIEWER_EVENT, sync);
      window.removeEventListener("storage", sync);
    };
  }, []);

  useEffect(() => {
    setMobileOpen(false);
  }, [location.pathname]);

  useEffect(() => {
    window.localStorage.setItem("trustgraph.sidebar", collapsed ? "collapsed" : "expanded");
  }, [collapsed]);

  // Global ⌘K / Ctrl+K shortcut.
  useEffect(() => {
    const handler = (event: KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        setPaletteOpen((open) => !open);
      }
    };
    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, []);

  useEffect(() => {
    const closeMenu = () => setUserMenuOpen(false);
    if (userMenuOpen) {
      window.addEventListener("click", closeMenu);
      return () => window.removeEventListener("click", closeMenu);
    }
  }, [userMenuOpen]);

  const path = location.pathname;
  const baseRoute = Object.keys(TITLES)
    .filter((route) => route !== "/" && path.startsWith(route))
    .sort((a, b) => b.length - a.length)[0];
  const meta = path === "/" ? TITLES["/"] : baseRoute ? TITLES[baseRoute] : TITLES["/"];
  const isProfileDetail = /^\/profiles\/\d+$/.test(path);
  const healthOk = health.data?.status === "ok";

  return (
    <div className="app-shell">
      {mobileOpen ? <div className="sidebar-backdrop" onClick={() => setMobileOpen(false)} /> : null}

      <aside className={`sidebar${collapsed ? " collapsed" : ""}${mobileOpen ? " mobile-open" : ""}`}>
        <Link to="/" className="sidebar-brand" style={{ color: "inherit", textDecoration: "none" }} title="TrustGraph — Customer Intelligence Platform">
          <span className="brand-mark">
            <BrandLogo size={22} />
          </span>
          <span className="brand-text">
            <div className="brand-name">TrustGraph</div>
            <div className="brand-sub">Customer Intelligence</div>
          </span>
        </Link>

        <nav className="sidebar-nav" aria-label="Primary">
          {NAV_GROUPS.map((group) => (
            <div key={group.label}>
              <div className="nav-section-label">{group.label}</div>
              {group.items.map((item) => (
                <NavLink
                  key={item.to}
                  to={item.to}
                  end={item.end}
                  className={({ isActive }) => `nav-item${isActive ? " active" : ""}`}
                  title={item.label}
                >
                  <item.icon size={17} />
                  <span className="nav-label">{item.label}</span>
                  {item.pendingBadge && pendingReviews > 0 ? <span className="nav-badge num">{pendingReviews}</span> : null}
                </NavLink>
              ))}
            </div>
          ))}
        </nav>

        <div className="sidebar-system" title={healthOk ? "Backend API connected" : "Backend API unreachable"}>
          <span className="health-dot" style={healthOk ? undefined : { background: "var(--danger)" }} />
          <span className="sidebar-system-info">
            <div className="sidebar-system-label">TrustGraph API</div>
            <div className="sidebar-system-value">
              {health.loading ? "Connecting…" : healthOk ? `v${health.data?.version} · online` : "offline"}
            </div>
          </span>
        </div>

        <div className="sidebar-footer">
          <span className="sidebar-footer-text">Customer Intelligence Platform</span>
          <button
            className="sidebar-collapse-btn"
            onClick={() => setCollapsed((value) => !value)}
            title={collapsed ? "Expand sidebar" : "Collapse sidebar"}
            aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
          >
            <span style={{ display: "inline-flex", transform: collapsed ? "scaleX(-1)" : undefined }}>
              <IconPanelLeft size={14} />
            </span>
          </button>
        </div>
      </aside>

      <div className="app-main">
        <header className="topbar">
          <button className="mobile-menu-btn" onClick={() => setMobileOpen((open) => !open)} aria-label="Toggle navigation">
            <IconMenu size={16} />
          </button>
          <nav className="breadcrumbs" aria-label="Breadcrumb">
            <span>{meta.section}</span>
            <IconChevron size={12} />
            <span className="crumb-current">{isProfileDetail ? "Profile detail" : meta.title}</span>
          </nav>

          <div className="topbar-right">
            <button className="search-trigger" onClick={() => setPaletteOpen(true)} aria-label="Open global search">
              <IconSearch size={14} />
              <span className="search-trigger-label">Search customers, batches…</span>
              <span className="kbd">⌘K</span>
            </button>

            <span className="health-pill" title="GET /api/health">
              <span className={`health-dot${healthOk ? "" : " down"}`} />
              {health.loading
                ? "Checking API…"
                : healthOk
                  ? `API v${health.data?.version} · DB connected`
                  : "API offline"}
            </span>

            <div className="theme-toggle" role="group" aria-label="Theme">
              <button
                className={pref === "light" ? "on" : ""}
                onClick={() => setPref("light")}
                title="Light theme"
                aria-label="Light theme"
              >
                <IconSun size={14} />
              </button>
              <button
                className={pref === "dark" ? "on" : ""}
                onClick={() => setPref("dark")}
                title="Dark theme"
                aria-label="Dark theme"
              >
                <IconMoon size={14} />
              </button>
              <button
                className={pref === "system" ? "on" : ""}
                onClick={() => setPref("system")}
                title="Follow system"
                aria-label="Follow system theme"
              >
                <IconMonitor size={14} />
              </button>
            </div>

            <div className="user-menu" onClick={(event) => event.stopPropagation()}>
              <button className="user-chip" onClick={() => setUserMenuOpen((open) => !open)} aria-expanded={userMenuOpen}>
                <span className="avatar">{reviewerInitials(reviewer)}</span>
                <span>
                  <span className="user-chip-name">{reviewer || "Set reviewer name"}</span>
                  <span className="user-chip-role">Data Reviewer</span>
                </span>
              </button>
              {userMenuOpen ? (
                <div className="popover">
                  <div className="popover-title">Reviewer identity</div>
                  <ReviewerNameForm onSaved={() => setUserMenuOpen(false)} />
                  <div className="popover-hint">
                    The reviewer name is stored locally in your browser and recorded with every
                    review decision for the audit trail.
                  </div>
                </div>
              ) : null}
            </div>
          </div>
        </header>

        <main className="app-content">
          <Outlet />
        </main>
      </div>

      {paletteOpen ? <SearchPalette onClose={() => setPaletteOpen(false)} onNavigate={(target) => { setPaletteOpen(false); navigate(target); }} /> : null}

      <div className="toast-stack" aria-live="polite">
        {toasts.map((item) => (
          <div key={item.id} className={`toast ${item.kind}`}>
            <ToastIcon kind={item.kind} />
            <span>{item.text}</span>
            <button className="toast-dismiss" onClick={() => dismissToast(item.id)} aria-label="Dismiss notification">
              <ToastDismissIcon size={14} />
            </button>
          </div>
        ))}
      </div>
    </div>
  );
}

/* ------------------------- reviewer identity ------------------------- */

function reviewerInitials(name: string): JSX.Element {
  const trimmed = name.trim();
  if (!trimmed) return <IconUser size={14} />;
  const parts = trimmed.split(/\s+/).slice(0, 2);
  const initialsText = parts.map((part) => part[0]?.toUpperCase() ?? "").join("");
  return <>{initialsText}</>;
}

function ReviewerNameForm({ onSaved }: { onSaved: () => void }) {
  const [name, setName] = useState(readReviewer());
  const inputRef = useRef<HTMLInputElement>(null);
  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        window.localStorage.setItem(REVIEWER_STORAGE_KEY, name.trim());
        window.dispatchEvent(new CustomEvent(REVIEWER_EVENT));
        onSaved();
      }}
    >
      <input
        ref={inputRef}
        className="input"
        style={{ width: "100%" }}
        placeholder="e.g. Dana Ruiz"
        value={name}
        onChange={(event) => setName(event.target.value)}
        aria-label="Reviewer name"
      />
      <button className="btn btn-primary btn-sm" style={{ marginTop: 10, width: "100%" }} type="submit" disabled={!name.trim()}>
        Save
      </button>
    </form>
  );
}

/* --------------------------- search palette -------------------------- */

interface PaletteResult {
  id: string;
  group: string;
  label: string;
  sub?: string;
  icon: React.ReactNode;
  target: string;
}

function SearchPalette({ onClose, onNavigate }: { onClose: () => void; onNavigate: (target: string) => void }) {
  const [query, setQuery] = useState("");
  const [profileResults, setProfileResults] = useState<PaletteResult[]>([]);
  const batches = useApi(() => listBatches(50), []);
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    inputRef.current?.focus();
  }, []);

  useEffect(() => {
    const handler = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, [onClose]);

  // Unified-customer search runs against the real profiles endpoint.
  useEffect(() => {
    const trimmed = query.trim();
    if (trimmed.length < 2) {
      setProfileResults([]);
      return;
    }
    let cancelled = false;
    const timer = window.setTimeout(() => {
      listProfiles({ limit: 5, q: trimmed })
        .then((data) => {
          if (cancelled) return;
          setProfileResults(
            data.profiles.map((profile) => ({
              id: `profile-${profile.id}`,
              group: "Unified customers",
              label: profile.canonical_name,
              sub: `Customer 360 · ${profile.member_count} record(s)`,
              icon: <IconProfile size={15} />,
              target: `/profiles/${profile.id}`,
            })),
          );
        })
        .catch(() => {
          if (!cancelled) setProfileResults([]);
        });
    }, 220);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [query]);

  const pageResults = useMemo(() => {
    const pages: PaletteResult[] = [
      { id: "page-overview", group: "Pages", label: "Executive Dashboard", sub: "Live intelligence overview", icon: <IconDashboard size={15} />, target: "/" },
      { id: "page-data-sources", group: "Pages", label: "Data Sources & Import", sub: "Upload and validate customer files", icon: <IconUpload size={15} />, target: "/data-sources" },
      { id: "page-matching", group: "Pages", label: "Matching Workspace", sub: "Run and inspect entity resolution", icon: <IconMatch size={15} />, target: "/matching" },
      { id: "page-reviews", group: "Pages", label: "Human Review Queue", sub: "Accept, reject or keep candidate pairs", icon: <IconReview size={15} />, target: "/reviews" },
      { id: "page-profiles", group: "Pages", label: "Customer Profiles", sub: "Customer 360 with provenance", icon: <IconProfile size={15} />, target: "/profiles" },
      { id: "page-graph", group: "Pages", label: "Knowledge Graph", sub: "Customers, records and relationships", icon: <IconGraph size={15} />, target: "/graph" },
      { id: "page-audit", group: "Pages", label: "Audit Logs", sub: "Append-only event trail", icon: <IconAudit size={15} />, target: "/audit" },
      { id: "page-settings", group: "Pages", label: "Settings", sub: "Engine configuration and health", icon: <IconSettings size={15} />, target: "/settings" },
    ];
    const trimmed = query.trim().toLowerCase();
    if (!trimmed) return pages;
    return pages.filter((page) => page.label.toLowerCase().includes(trimmed) || (page.sub ?? "").toLowerCase().includes(trimmed));
  }, [query]);

  const filteredBatches = useMemo(() => {
    const trimmed = query.trim().toLowerCase();
    const source = (batches.data?.batches ?? []).map<PaletteResult>((batch) => ({
      id: `batch-${batch.batch_identifier}`,
      group: "Import batches",
      label: batch.batch_identifier,
      sub: `${batch.filename} · ${batch.successful_records} record(s)`,
      icon: <IconFile size={15} />,
      target: "/data-sources",
    }));
    if (!trimmed) return source.slice(0, 4);
    return source.filter((batch) => batch.label.toLowerCase().includes(trimmed) || batch.sub?.toLowerCase().includes(trimmed));
  }, [batches.data, query]);

  const trimmed = query.trim();
  const noProfiles = trimmed.length < 2;
  const results = [...pageResults, ...profileResults, ...filteredBatches];

  return (
    <div className="modal-backdrop" style={{ alignItems: "flex-start", paddingTop: "14vh" }} onClick={onClose} role="presentation">
      <div className="palette" role="dialog" aria-modal="true" aria-label="Global search" onClick={(event) => event.stopPropagation()}>
        <div className="palette-input-row">
          <IconSearch size={16} />
          <input
            ref={inputRef}
            className="palette-input"
            placeholder="Search pages, unified customers, import batches…"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            aria-label="Search query"
          />
          <span className="kbd">Esc</span>
        </div>
        <div className="palette-results">
          {results.length === 0 ? (
            <div className="palette-empty">
              {noProfiles && trimmed.length >= 2 ? "Nothing found for this query." : "Type to search — customer names search the live database."}
            </div>
          ) : (
            renderGrouped(results, onNavigate)
          )}
        </div>
        <div className="palette-footer">
          <span className="inline-flex" style={{ gap: 6 }}>
            <IconCommand size={12} /> Open with ⌘K / Ctrl+K
          </span>
          <span className="inline-flex" style={{ gap: 6, marginLeft: "auto" }}>
            <IconDatabase size={12} /> Customers & batches come from the live API
          </span>
        </div>
      </div>
    </div>
  );
}

function renderGrouped(results: PaletteResult[], onNavigate: (target: string) => void) {
  const groups = new Map<string, PaletteResult[]>();
  for (const result of results) {
    const list = groups.get(result.group) ?? [];
    list.push(result);
    groups.set(result.group, list);
  }
  return Array.from(groups.entries()).map(([group, items]) => (
    <div key={group}>
      <div className="palette-group">{group}</div>
      {items.map((item) => (
        <button key={item.id} className="palette-item" onClick={() => onNavigate(item.target)}>
          <span className="palette-item-icon">{item.icon}</span>
          <span className="palette-item-label">
            <div>{item.label}</div>
            {item.sub ? <div className="palette-item-sub">{item.sub}</div> : null}
          </span>
        </button>
      ))}
    </div>
  ));
}
